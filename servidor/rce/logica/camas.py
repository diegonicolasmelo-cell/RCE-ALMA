"""Camas del RCE: ingreso, alta, traslado a cama vacía, identificación e historia de entrega.

Porte de `v2/svc_camas.gs` (`ingresarPaciente`, `darAltaPaciente`, `moverACamaVacia`, `_limpiarCamaInterno`,
`rutValido`, `_rutNormal`, `generarCodPaciente`, `_codUnico`, `obtenerCama`), de lo que esas funciones llaman en
otros archivos (`_agregarHitoInterno` de svc_timeline.gs, `validarPayloadIngreso` de dominio_validacion.gs,
`calcularPI` de dominio_calculos.gs, `_tsDesdeHora` y `diasVMReloj` de infra_fechas.gs) y de `guardarIdentificacion`,
`guardarHistoriaEntrega` y `_historiaAnonima` de svc_kaptus.gs. Commit de Diego 499358a.
De 0b22283 (7.20-7.31): `_CAMA_RESTOS_EPISODIO` (alta e ingreso), CORRECCIONES_JSON en el alta y la hora exacta
del ingreso con fecha y hora declaradas (y la marca del celular).

Convenciones del porte (iguales en equipos.py, turnos.py y kaptus_acciones.py):
- Las filas son «celdas de la planilla» (`rce.logica.repo`). `repo` no devuelve las celdas vacías; donde Diego lee
  un objeto completo de la hoja (`esquemaFilaAObjeto`: toda columna, vacía = ''), aquí se usa `completa()`.
- `ok(data)`/`err(msg, codigo)` de Diego → `{"ok": True, "data": …}` / `{"ok": False, "error": …, "codigo": …}`.
- `conLock` → `con_candado()`: el candado con nombre `CANDADO` (el único script lock de Apps Script) con 10 s de
  espera. Es reentrante: si quien llama ya lo tiene (misma conexión), la transacción anidada no espera.
- Diferencia deliberada: Diego atrapa la excepción adentro del candado y devuelve `err('<función>: ' + mensaje)`
  con lo que alcanzó a escribir; aquí la transacción se deshace entera y el mensaje lleva solo el tipo de error
  (nunca datos del paciente).
- La hora sale de `ahora` (datetime con zona); los identificadores al azar, de `rce.logica.ids`.

Nombre y RUT viven cifrados en la base: los lee y escribe `repo`; aquí no se registran en logs ni en mensajes."""
import logging
import math
import re
import unicodedata
from datetime import date, datetime, timedelta

from rce import esquema

from . import auditoria, candado, config, fechas, ids, js, rango, repo

registro_log = logging.getLogger("rce")

CANDADO = "movil"
ESPERA_CANDADO_S = 10
HISTORIA_MAX = 20000          # svc_kaptus.gs: tope de la historia (solo protege la celda)
DESEGRESO_TOPE = 45000        # svc_camas.gs: tope de la instantánea para deshacer el egreso

VALIDACION, NO_ENCONTRADO, LOCK_TIMEOUT, INTERNO = "VALIDACION", "NO_ENCONTRADO", "LOCK_TIMEOUT", "INTERNO"


# ---------------------------------------------------------------------------
# Utilidades comunes del porte
# ---------------------------------------------------------------------------

def ok(data=None) -> dict:
    return {"ok": True, "data": data}


def err(msg: str, codigo: str = INTERNO) -> dict:
    return {"ok": False, "error": msg, "codigo": codigo or INTERNO}


MARCA_SIN_PID = "sin-pid:"


def pid_coincide(pid_cliente, cama: "dict | None", id_cama) -> bool:
    """¿El paciente que manda la pantalla es el de la cama? Una cama ocupada SIN PATIENT_ID (ingreso antiguo o por el
    celular; M2 de la revisión del PR #68) se nombra con el marcador `sin-pid:<idCama>`: vale solo si esa misma cama
    sigue ocupada y sin PATIENT_ID bajo el candado. Límite: el marcador nombra la cama, no al paciente; dos ingresos
    seguidos sin PATIENT_ID en la misma cama no se distinguen (H2). Así no queda inoperable desde la pantalla y un marcador nunca calza con un
    paciente real ni con otra cama."""
    pid = js.recortar(js.texto(pid_cliente))
    actual = js.recortar(s((cama or {}).get("PATIENT_ID")))
    if pid == MARCA_SIN_PID + js.recortar(js.texto(id_cama)):
        # H1 de la segunda revisión: una cama LIBRE también tiene PATIENT_ID vacío; el marcador exige que siga ocupada.
        # (DESEGRESAR compara contra la fila del archivo, sin OCUPADA: ahí basta el PATIENT_ID vacío.)
        return cama is not None and actual == "" and config.es_verdadero(cama.get("OCUPADA", True))
    return actual != "" and pid == actual


def otro_paciente(pid_cliente, cama: "dict | None", id_cama) -> "dict | None":
    """Pestaña vieja (arreglo A2 de las escrituras de la pantalla): si el cliente manda el paciente que tenía a la vista y
    no es el de la cama leída bajo el candado, la cama cambió de paciente (alta + ingreso, traslado) y la acción se
    rechaza sin escribir. Sin paciente del cliente no compara (como Diego): desde la pantalla, `rce.api.pid_pantalla`
    ya exigió que venga. Nunca nombra a ninguno de los dos pacientes."""
    if not js.verdad(pid_cliente) or pid_coincide(pid_cliente, cama, id_cama):
        return None
    return err(f"La cama {js.texto(id_cama)} tiene ahora otro paciente: recarga la pantalla con 🔄. No se guardó nada.",
               VALIDACION)


def con_candado(nombre_funcion: str, hacer):
    """conLock(fn) + el try/catch de la función de Diego."""
    try:
        with candado.bajo_candado(CANDADO, ESPERA_CANDADO_S):
            return hacer()
    except candado.Ocupado:
        return err("Sistema ocupado (otra escritura en curso). Reintenta.", LOCK_TIMEOUT)
    except Exception as e:  # noqa: BLE001 — como Diego: la función responde err(), no lanza
        registro_log.warning("%s: %s", nombre_funcion, type(e).__name__)
        return err(f"{nombre_funcion}: {type(e).__name__}", INTERNO)


def v(objeto, clave):
    """`obj.CLAVE` de un objeto completo de la hoja: '' si la celda está vacía (o si no hay objeto)."""
    if not isinstance(objeto, dict):
        return ""
    valor = objeto.get(clave, "")
    return "" if valor is None else valor


def s(x) -> str:
    """`String(x || '')`."""
    return js.texto(js.o(x, ""))


def completa(hoja: str, celdas: "dict | None") -> dict:
    """El objeto que arma `esquemaFilaAObjeto`: todas las columnas de la hoja en su orden ('' si está vacía)."""
    celdas = celdas or {}
    salida = {c.nombre: celdas.get(c.nombre, "") for c in esquema.hoja(hoja).columnas if not c.excluida}
    for clave, valor in celdas.items():  # columnas fuera del esquema (x_extras): como las trae repo
        salida.setdefault(clave, valor)
    return salida


def buscar_completa(hoja: str, columna_id: str, valor) -> "dict | None":
    """repoBuscarPorId con el objeto completo."""
    celdas = repo.buscar(hoja, columna_id, valor)
    return None if celdas is None else completa(hoja, celdas)


def leer_donde(hoja: str, columna_id: str, valor) -> list:
    """repoLeerTodos(hoja, col, valor): filas cuya celda, como texto recortado, es igual a `valor` (completas)."""
    buscado = js.recortar(js.texto(valor))
    filas = [fila for fila, celda in repo.columna(hoja, columna_id) if js.recortar(js.texto(celda)) == buscado]
    leidas = repo.leer_filas(hoja, filas)   # de una vez: una consulta por fila crecía con el episodio
    return [completa(hoja, leidas.get(fila)) for fila in filas]


def leer_todos(hoja: str) -> list:
    return [completa(hoja, celdas) for celdas in repo.leer(hoja)]


def stat_iso(x) -> str:
    """_statISO: 'yyyy-MM-dd' (Sheets puede devolver Date)."""
    if not js.verdad(x):
        return ""
    if isinstance(x, (date, datetime)):
        return x.strftime("%Y-%m-%d")
    return js.texto(x)[:10]


_FLOTANTE = re.compile(r"^[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?", re.ASCII)


def flotante(x):
    """parseFloat(x): el número del principio del texto, o math.nan."""
    if isinstance(x, (int, float)) and not isinstance(x, bool):
        return float(x)
    t = js.recortar(js.texto(x)) if x is not None else ""
    if t.startswith(("Infinity", "+Infinity")):
        return math.inf
    if t.startswith("-Infinity"):
        return -math.inf
    m = _FLOTANTE.match(t)
    return float(m.group(0)) if m else math.nan


def redondear(x: float):
    """Math.round(x): hacia arriba en .5. Devuelve int."""
    return math.floor(x + 0.5)


def numero_js(x):
    """Un float entero se escribe como entero (en JS 57 y 57.0 son el mismo número)."""
    if isinstance(x, float) and math.isfinite(x) and x.is_integer():
        return int(x)
    return x


# ---------------------------------------------------------------------------
# RUT y código del paciente
# ---------------------------------------------------------------------------

def _rut_limpio(rut) -> str:
    return re.sub(r"[^0-9K]", "", s(rut).upper())


def rut_normal(rut) -> str:
    """_rutNormal: sin puntos ni espacios, guion antes del dígito, K mayúscula ('' si no alcanza)."""
    t = _rut_limpio(rut)
    if len(t) < 2:
        return ""
    return t[:-1] + "-" + t[-1]


def rut_valido(rut) -> bool:
    """rutValido: dígito verificador módulo 11. Vacío es válido (el RUT es opcional)."""
    t = _rut_limpio(rut)
    if not t:
        return True
    if len(t) < 2:
        return False
    cuerpo, dv = t[:-1], t[-1]
    if not re.fullmatch(r"[0-9]+", cuerpo):
        return False
    suma, mult = 0, 2
    for d in reversed(cuerpo):
        suma += int(d) * mult
        mult = 2 if mult == 7 else mult + 1
    resto = 11 - (suma % 11)
    esperado = "0" if resto == 11 else ("K" if resto == 10 else str(resto))
    return dv == esperado


# --- RUT obligatorio mientras el paciente esté hospitalizado (Manuel, 13-dic-2026; diferencia deliberada con 0b22283,
# donde el RUT es opcional). Una sola regla para todas las puertas: ingreso, identificación, evolución y Coordinación.

FALTA_IDENTIFICACION = "FALTA_IDENTIFICACION"
_RUT_QUE_IDENTIFICA = re.compile(r"[0-9]{7,8}[0-9K]")


def rut_identifica(rut) -> bool:
    """¿Es el RUT de alguien? A diferencia de `rut_valido` (porte de Diego, donde vacío o «NN» son válidos), exige 7 u 8
    dígitos y su verificador: el mismo criterio de la app (`validarRut`, src/core/sinapse.ts)."""
    t = _rut_limpio(rut)
    resto = re.sub("[0-9Kk.\\-\\s\u2010-\u2015\u2212]", "", s(rut))   # «NN 12.345.678-5» no es un RUT
    return not resto and bool(_RUT_QUE_IDENTIFICA.fullmatch(t)) and int(t[:-1]) > 0 and rut_valido(t)


def rut_para_comparar(rut) -> str:
    """rut_normal sin los ceros de la izquierda: «01.234.567-4» y «1.234.567-4» son la misma persona."""
    return rut_normal(rut).lstrip("0")


CODIGO_MAX = 20
_GUIONES = re.compile("[\u2010-\u2015\u2212]")   # los que pone el teclado del teléfono


def codigo_normal(cod) -> str:
    """El código de paciente o número de ficha para comparar: en mayúsculas y sin espacios, puntos ni guiones, salvo
    entre dos cifras, donde separan números distintos («CP-1.1» no es «CP-11»). Cortado como se guarda."""
    t = _GUIONES.sub("-", js.recortar(s(cod))[:CODIGO_MAX]).upper()
    t = re.sub(r"(?<=[0-9])[\s.\-]+(?=[0-9])", "_", t)
    return re.sub(r"[\s.\-]", "", t)


_NO_ES_CODIGO = re.compile(r"NN|S/?N[0-9]|SIN|CAMA|SALA|BOX|HAB|PIEZA|UCI|UTI|UPC"
                           r"|[^0-9]*(19|20)[0-9]{2}$|[^0-9]*[0-9]{1,4}[_/][0-9]{1,2}[_/][0-9]{1,4}$")


def codigo_compara(cod) -> str:
    """El código normalizado si alcanza para decir que dos pacientes son el mismo o son otro; si no, "". Más exigente que
    `codigo_identifica` (que basta para ingresar): con «NN 7» o «Cama 6» dos pacientes seguidos quedaban unidos. Pide
    tres cifras o más y que no sea «NN», la cama o la sala con un número, ni una fecha o un año («Extranjero 2026»)."""
    t = codigo_normal(cod)
    return t if len(re.sub("[^0-9]", "", t)) >= 3 and codigo_identifica(t) and not _NO_ES_CODIGO.match(t) else ""


def codigo_identifica(cod) -> bool:
    """Un código o ficha lleva algún número: «NN», «S/N» o «sin ficha» no distinguen a un paciente de otro."""
    return bool(re.search(r"[1-9]", codigo_normal(cod)))   # ya cortado: lo que no se guarda no identifica


def falta_identificacion(rut, cod) -> "dict | None":
    """El rechazo de un ingreso sin RUT válido y, en NN, sin código de paciente ni número de ficha; o None."""
    if js.recortar(s(rut)):
        return None if rut_identifica(rut) else err("El RUT no es válido (revisa el dígito verificador). No se ingresó "
                                                    "al paciente.", VALIDACION)
    if codigo_identifica(cod):
        return None
    return err("Falta el RUT. Si es NN o no tiene RUT chileno, escribe su código de paciente o número de ficha (con "
               "números). No se ingresó al paciente.", FALTA_IDENTIFICACION)


def hospitalizado_en_otra_cama(rut, cod, id_cama) -> str:
    """La otra cama ocupada donde ya está ese paciente (por RUT o, sin RUT, por código), o "". Un ingreso repetido deja
    al mismo paciente en dos camas; DESEGRESAR ya lo impedía."""
    r = rut_para_comparar(rut) if rut_identifica(rut) else ""
    c = "" if r else codigo_compara(cod)
    if not r and not c:
        return ""
    for x in repo.leer("CAMAS_ESTADO"):
        if js.texto(x.get("ID_CAMA")) == js.texto(id_cama) or not config.es_verdadero(x.get("OCUPADA")):
            continue
        if (r and rut_identifica(x.get("RUT")) and rut_para_comparar(x.get("RUT")) == r) \
                or (c and codigo_compara(x.get("COD_HOSPITAL")) == c):
            return js.texto(x.get("ID_CAMA"))
    return ""


def ya_hospitalizado(rut, cod, id_cama) -> "dict | None":
    """El rechazo de un ingreso de quien ya ocupa otra cama, o None."""
    otra = hospitalizado_en_otra_cama(rut, cod, id_cama)
    return err(f"Ese paciente ya está hospitalizado en la cama {otra} (mismo RUT o código). Si cambió de cama, muévelo; si "
               "esa estadía ya terminó, dale el alta allá; si es otro, revisa el RUT. No se ingresó.", VALIDACION) if otra else None


def vaciado_de_identificacion(cama: dict, rut, cod) -> "dict | None":
    """El rechazo de un cambio que dejaría a un paciente hospitalizado sin el RUT que tiene o, si no tiene, sin su código
    o ficha; o None. Lo que no identifica a nadie (un RUT antiguo inválido) sí se puede quitar."""
    if rut_identifica(rut):
        return None
    if rut_identifica(cama.get("RUT")):
        return err("El RUT no se puede borrar mientras el paciente esté hospitalizado: si está malo, escribe el correcto. "
                   "No se guardó nada.", VALIDACION)
    if codigo_identifica(cama.get("COD_HOSPITAL")) and not codigo_identifica(cod):
        return err("Este paciente no tiene RUT: su código o número de ficha no se puede borrar hasta completarlo. "
                   "No se guardó nada.", VALIDACION)
    return None


def sin_acentos(texto) -> str:
    """_sinAcentos."""
    t = unicodedata.normalize("NFD", s(texto))
    t = re.sub("[̀-ͯ]", "", t)
    return t.replace("ñ", "n").replace("Ñ", "N")


def generar_cod_paciente(nombre_completo, edad, fecha_ingreso_iso, *, ahora) -> str:
    """generarCodPaciente: ddmmyy + inicial del nombre + primer apellido (≤8) + inicial del 2º apellido + edad."""
    iso = js.texto(js.o(fecha_ingreso_iso, fechas.hoy(ahora)))[:10]
    ddmmyy = iso[8:10] + iso[5:7] + iso[2:4]
    toks = sin_acentos(js.recortar(s(nombre_completo))).split()
    ini_n = ap1 = ap2i = ""
    if len(toks) >= 3:
        ini_n, ap1, ap2i = toks[0][0], toks[-2], toks[-1][0]
    elif len(toks) == 2:
        ini_n, ap1 = toks[0][0], toks[1]
    elif len(toks) == 1:
        ini_n = toks[0][0]
    e = js.entero(edad)
    e_txt = js.recortar(js.texto(e)) if e else ""
    return ddmmyy + ini_n.upper() + ap1.lower()[:8] + ap2i.lower() + e_txt


def cod_unico(cod: str) -> str:
    """_codUnico: sufijo -2, -3… si otro paciente activo ya tiene ese código."""
    activos = [js.texto(c["COD_PACIENTE"]) for c in leer_todos("CAMAS_ESTADO") if config.es_verdadero(c["OCUPADA"])]
    if cod not in activos:
        return cod
    n = 2
    while f"{cod}-{n}" in activos:
        n += 1
    return f"{cod}-{n}"


# ---------------------------------------------------------------------------
# Cálculos y fechas que usa el ingreso
# ---------------------------------------------------------------------------

def calcular_pi(sexo, talla_cm):
    """calcularPI (Devine): peso ideal en kg, 0 si falta sexo o talla."""
    t = flotante(talla_cm)
    if not js.verdad(t) or t <= 0 or not js.verdad(sexo):
        return 0
    base = 50 if js.texto(sexo).upper() == "M" else 45.5
    return numero_js(redondear((base + 0.91 * (t - 152.4)) * 10) / 10)


def _rango(errs: list, val, etiqueta: str, minimo, maximo, entero: bool) -> None:
    if val is None or val == "":
        return
    num = js.entero(val) if entero else flotante(val)
    if num is None or (isinstance(num, float) and math.isnan(num)) or num < minimo or num > maximo:
        errs.append(f"{etiqueta} fuera de rango ({minimo}-{maximo}): {js.texto(val)}")


def validar_payload_ingreso(d) -> list:
    """validarPayloadIngreso."""
    if not d:
        return ["Payload vacío"]
    errs = []
    if not js.verdad(d.get("idCama")) and not js.verdad(d.get("ID_CAMA")):
        errs.append("Falta idCama")
    nombre = js.o(d.get("nombre"), d.get("NOMBRE"), d.get("PAC_NOMBRE"))
    if not js.verdad(nombre) or js.recortar(js.texto(nombre)) == "":
        errs.append("Falta nombre del paciente")
    firma = js.o(d.get("firmaKine"), d.get("PLAN_FIRMA_KINE"), d.get("FIRMA_KINE"))
    if not js.verdad(firma) or js.recortar(js.texto(firma)) == "":
        errs.append("Falta firma del kinesiólogo")
    _rango(errs, js.o(d.get("edad"), d.get("EDAD")), "Edad", 15, 110, True)
    _rango(errs, js.o(d.get("talla"), d.get("TALLA_CM")), "Talla (cm)", 100, 230, False)
    return errs


def ts_desde_hora(hora, *, ahora) -> str:
    """_tsDesdeHora: la ocurrencia más reciente de esa hora (hoy si ya pasó, si no ayer)."""
    h = fechas.hora_valida(hora)
    if not h:
        return ""
    hoy = fechas.hoy(ahora)
    if h <= fechas.hora(ahora):
        return hoy + " " + h
    return fechas.restar_dias(hoy, 1) + " " + h


def dias_vm_reloj(ts_inicio, fecha_inicio, ts_ref, fecha_ref):
    """diasVMReloj: bloques de 24 h desde el inicio (CONFIG VM_POR_HORAS) o, sin hora, días calendario."""
    por_horas = js.recortar(js.texto(js.o(config.valor("VM_POR_HORAS", "TRUE"), "TRUE"))).upper() != "FALSE"
    if por_horas and js.verdad(ts_inicio) and js.verdad(ts_ref):
        horas = fechas.horas_entre_ts(ts_inicio, ts_ref)
        if horas != "":
            return max(0, math.floor(horas / 24))
        if fechas.ms_de_ts(ts_inicio) is not None and fechas.ms_de_ts(ts_ref) is not None:
            return 0
    return fechas.dias_entre(fecha_inicio, fecha_ref)


def apache_norm(x):
    """_apacheNorm: entero 0-71 escrito tal cual, o ''."""
    if x is None or js.recortar(js.texto(x)) == "":
        return ""
    n = js.entero(x)
    return n if n is not None and 0 <= n <= 71 and str(n) == js.recortar(js.texto(x)) else ""


# ---------------------------------------------------------------------------
# Lectura de una cama y TIMELINE
# ---------------------------------------------------------------------------

def obtener_cama(id_cama, *, ahora) -> dict:
    """obtenerCama: la fila completa más DIA_ESTADIA, DIAS_VM, DIAS_VA y TIMELINE."""
    try:
        c = buscar_completa("CAMAS_ESTADO", "ID_CAMA", js.texto(id_cama))
        if c is None:
            return err(f'Cama "{js.texto(id_cama)}" no encontrada.', NO_ENCONTRADO)
        c = rango.espejo_vigente(c, ahora)
        hoy = fechas.hoy(ahora)
        if config.es_verdadero(c["OCUPADA"]):
            c["OCUPADA"] = True
            c["DIA_ESTADIA"] = fechas.dias_entre(c["FECHA_INGRESO"], hoy)
            c["DIAS_VM"] = (dias_vm_reloj(c["TS_INICIO_SOPORTE"], c["FECHA_INICIO_SOPORTE"], fechas.ts(ahora), hoy)
                            if c["SOPORTE"] == "VM" else 0)
            c["DIAS_VA"] = (fechas.dias_entre(c["FECHA_INICIO_VA"], hoy)
                            if js.verdad(c["VIA_AEREA"]) and c["VIA_AEREA"] != "Natural" else 0)
        else:
            c["OCUPADA"] = False
        try:
            c["TIMELINE"] = js.parse(c["TIMELINE_JSON"]) if js.verdad(c["TIMELINE_JSON"]) else []
        except (ValueError, TypeError):
            c["TIMELINE"] = []
        return ok(c)
    except Exception as e:  # noqa: BLE001
        return err(f"obtenerCama: {type(e).__name__}", INTERNO)


# Columnas de CAMAS_ESTADO que la pantalla no lee (revisado en v2/index.html de Diego, d15a990): el correo de quien
# escribió (la pantalla muestra la firma) y la línea de tiempo en texto (ya va leída en TIMELINE). Las escrituras las
# toman de la sesión y de la base, nunca del cliente, así que no viajan a la pantalla.
SOLO_SERVIDOR = ("AUTOR_EMAIL", "TIMELINE_JSON")


def para_pantalla(cama: dict) -> dict:
    """La cama sin las columnas de SOLO_SERVIDOR, y cada hito de su TIMELINE sin AUTOR_EMAIL (la pantalla muestra AUTOR,
    la firma). Copia: la lógica interna sigue viendo la fila completa."""
    salida = {k: x for k, x in cama.items() if k not in SOLO_SERVIDOR}
    if isinstance(salida.get("TIMELINE"), list):
        salida["TIMELINE"] = [{k: x for k, x in h.items() if k != "AUTOR_EMAIL"} if isinstance(h, dict) else h
                              for h in salida["TIMELINE"]]
    return salida


def obtener_todas_las_camas(*, ahora) -> dict:
    """obtenerTodasLasCamas: cada fila completa de CAMAS_ESTADO con sus días, la línea de tiempo, el VM de la cama, los
    equipos de apoyo y, si la cama tiene metas, el último control no anulado del celular (METAS_ULT)."""
    from . import equipos, kaptus_lote

    try:
        hoy, ts_ahora = fechas.hoy(ahora), fechas.ts(ahora)
        camas = rango.espejos_vigentes(leer_todos("CAMAS_ESTADO"), ahora)
        for c in camas:
            if config.es_verdadero(c["OCUPADA"]):
                c["OCUPADA"] = True
                c["DIA_ESTADIA"] = fechas.dias_entre(c["FECHA_INGRESO"], hoy)
                c["DIAS_VM"] = (dias_vm_reloj(c["TS_INICIO_SOPORTE"], c["FECHA_INICIO_SOPORTE"], ts_ahora, hoy)
                                if c["SOPORTE"] == "VM" else 0)
                c["DIAS_VA"] = (fechas.dias_entre(c["FECHA_INICIO_VA"], hoy)
                                if js.verdad(c["VIA_AEREA"]) and c["VIA_AEREA"] != "Natural" else 0)
                try:
                    c["TIMELINE"] = js.parse(c["TIMELINE_JSON"]) if js.verdad(c["TIMELINE_JSON"]) else []
                except (ValueError, TypeError):
                    c["TIMELINE"] = []
            else:
                c.update({"OCUPADA": False, "DIA_ESTADIA": 0, "DIAS_VM": 0, "DIAS_VA": 0, "TIMELINE": []})
        try:
            vm_por_cama, apoyo_por_cama = {}, {}
            for x in leer_todos("VENTILADORES"):
                if not config.es_verdadero(x.get("ACTIVO")) or x.get("UBIC_TIPO") != "CAMA" or not js.verdad(x.get("UBIC_DETALLE")):
                    continue
                cat = equipos.vm_categoria(x)
                id_ = js.texto(x["UBIC_DETALLE"])
                if equipos.vm_es_de_cama(cat):
                    vm_por_cama[id_] = {"id": js.texto(x.get("ID_VM")), "n": s(x.get("NOMBRE")), "e": s(x.get("ESTADO"))}
                else:
                    apoyo_por_cama.setdefault(id_, []).append({"id": js.texto(x.get("ID_VM")), "n": s(x.get("NOMBRE")),
                                                               "c": cat, "e": s(x.get("ESTADO"))})
            for c in camas:
                t = vm_por_cama.get(js.texto(c["ID_CAMA"]))
                c["VM_TAG"], c["VM_TAG_ESTADO"], c["VM_TAG_ID"] = (t["n"], t["e"], t["id"]) if t else ("", "", "")
                c["EQUIPOS_PACIENTE"] = apoyo_por_cama.get(js.texto(c["ID_CAMA"]), [])
        except Exception:  # noqa: BLE001 — como Diego: sin inventario legible, las camas salen sin equipo
            for c in camas:
                c.update({"VM_TAG": "", "VM_TAG_ESTADO": "", "VM_TAG_ID": "", "EQUIPOS_PACIENTE": []})
        for c in camas:
            if not c["OCUPADA"] or not js.recortar(s(c.get("METAS_JSON"))):
                continue
            try:
                vivos = [k for k in kaptus_lote.controles_de_episodio(c["PATIENT_ID"]) if k.get("ESTADO") != "anulado"]
                if vivos:
                    u = vivos[-1]
                    d = u.get("datos") if isinstance(u.get("datos"), dict) else {}
                    metas = {"hora": s(u.get("HORA_TOMA"))[11:16]}
                    for clave, campo in (("pam", "KAP_PAM"), ("spo2", "VENT_SPO2"), ("sas", "SED_SAS"), ("pic", "KAP_PIC"),
                                         ("pplat", "VENT_PPL"), ("vtkg", "CALC_ML_KG"), ("dp", "CALC_DP")):
                        if campo in d:   # JSON.stringify omite lo undefined
                            metas[clave] = d[campo]
                    c["METAS_ULT"] = metas
            except Exception:  # noqa: BLE001 — sin controles del celular, los chips quedan neutros
                pass
        return ok(camas)
    except Exception as e:  # noqa: BLE001
        return err(f"obtenerTodasLasCamas: {type(e).__name__}", INTERNO)


def _sincronizar_timeline_cama(id_cama: str) -> None:
    """_sincronizarTimelineCama: los últimos 30 hitos del episodio vigente en CAMAS_ESTADO.TIMELINE_JSON."""
    from django.db import transaction

    from rce.enrutador import ALIAS
    try:
        # Punto de guardado (revisión del PR #52): un error del cache se traga sin dejar la transacción de quien
        # llama a medias; el hito ya insertado sigue en pie.
        with transaction.atomic(using=ALIAS):
            cama = repo.buscar("CAMAS_ESTADO", "ID_CAMA", id_cama)
            pid = s(cama.get("PATIENT_ID") if cama else "")
            hitos = leer_donde("TIMELINE", "ID_CAMA", id_cama)
            if pid:
                hitos = [h for h in hitos if not s(h["PATIENT_ID"]) or s(h["PATIENT_ID"]) == pid]
            if not hitos:
                return
            hitos = sorted(hitos, key=lambda h: js.texto(h["TIMESTAMP"]), reverse=True)
            repo.actualizar("CAMAS_ESTADO", "ID_CAMA", id_cama, {"TIMELINE_JSON": js.stringify(hitos[:30])})
    except Exception as e:  # noqa: BLE001 — Diego: console.warn y sigue
        registro_log.warning("_sincronizarTimelineCama: %s", type(e).__name__)


def agregar_hito_interno(hito: dict, *, ahora) -> dict:
    """_agregarHitoInterno: inserta el hito en TIMELINE y refresca el cache de la cama. El insert no se protege: si
    falla, lanza y quien llama (bajo el candado) deshace y responde INTERNO, nunca ok sin hito."""
    id_hito = agregar_hito_sin_sync(hito, ahora=ahora)
    _sincronizar_timeline_cama(js.texto(hito.get("idCama")))
    return {"accion": "hito_agregado", "idHito": id_hito}


def agregar_hito_sin_sync(hito: dict, *, ahora) -> str:
    """_agregarHitoInternoSinSync: inserta el hito en TIMELINE (sin tocar el cache de la cama). Devuelve el ID_HITO."""
    pat_id = js.o(hito.get("patientId"), "")
    if not js.verdad(pat_id) and js.verdad(hito.get("idCama")):
        c = repo.buscar("CAMAS_ESTADO", "ID_CAMA", js.texto(hito["idCama"]))
        if c and js.verdad(c.get("PATIENT_ID")):
            pat_id = c["PATIENT_ID"]
    id_hito = ids.nuevo_uid("HITO", ahora)
    datos = hito.get("datos")
    repo.insertar("TIMELINE", {
        "ID_HITO": id_hito,
        "ID_CAMA": s(hito.get("idCama")),
        "PATIENT_ID": pat_id,
        "FECHA": js.o(hito.get("fecha"), fechas.hoy(ahora)),
        "TURNO": js.o(hito.get("turno"), "Dia"),
        "TIPO": js.o(hito.get("tipo"), "general"),
        "TEXTO": js.o(hito.get("texto"), ""),
        "AUTOR": js.o(hito.get("autor"), ""),
        "AUTOR_EMAIL": js.o(hito.get("autorEmail"), ""),
        "TIMESTAMP": fechas.ahora_ts(ahora),
        "DATOS_JSON": (datos if isinstance(datos, str) else js.stringify(datos)) if js.verdad(datos) else "",
    })
    return id_hito


# ---------------------------------------------------------------------------
# Ingreso
# ---------------------------------------------------------------------------

_FECHA_ISO = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")

# _CAMA_RESTOS_EPISODIO (svc_camas.gs, Diego 0b22283, 10-dic-2026): campos del episodio que se agregaron a CAMAS_ESTADO
# después de la lista del alta y nunca se vaciaban; el paciente siguiente los heredaba (PIM, adecuación del esfuerzo
# terapéutico, días de vía aérea previos…). Se vacían al dar de alta y otra vez al ingresar (camas que ya quedaron sucias).
CAMA_RESTOS_EPISODIO = {
    "ULT_PS": "", "ULT_PIM": "", "ULT_PIM_FECHA": "", "ULT_MRC_FIRMA": "", "ULT_FSS_FIRMA": "", "ULT_PIM_FIRMA": "",
    "AET_ACTIVA": False, "AET_NIVEL": "", "AET_FECHA": "", "UPOT_ACTIVO": False, "UPOT_MEDIDAS": "", "UPOT_FECHA": "",
    "VA_PREV_DIAS": "", "TS_DATOS_VA": "", "DISP_CONFIRMADO": "", "APACHE2": "",
}


INGRESO_DIAS_ATRAS = 60        # tope hacia atrás de la fecha de ingreso que manda el cliente (revisión del PR #72)
INGRESO_MARGEN_FUTURO_MIN = 10  # reloj del equipo adelantado (el mismo margen de _futura en kaptus_lote)


def ingreso_futuro(ts: str, ahora) -> bool:
    """¿Ese «AAAA-MM-DD HH:MM» pasa de ahora + INGRESO_MARGEN_FUTURO_MIN (reloj adelantado)?"""
    limite = datetime.strptime(fechas.ts(ahora), "%Y-%m-%d %H:%M") + timedelta(minutes=INGRESO_MARGEN_FUTURO_MIN)
    return datetime.strptime(ts[:16], "%Y-%m-%d %H:%M") > limite


def fecha_de_anoche(fecha, hora, ahora) -> str:
    """El único caso en que una hora de ingreso futura se corre al día anterior (RCE-KINE 7.32): de madrugada, antes de que
    parta el turno Día, con la fecha de hoy y una hora desde las 12:00. Devuelve la fecha de ayer; si no es eso, ''."""
    h, hoy = fechas.hora_valida(hora), fechas.hoy(ahora)
    if h and h >= "12:00" and js.texto(fecha) == hoy and fechas.ts(ahora) < fechas.ts_inicio_turno(hoy, "Dia"):
        return fechas.restar_dias(hoy, 1)
    return ""


def fecha_ingreso_invalida(fecha_ingreso, hora_ingreso, *, ahora) -> "str | None":
    """Revisión del PR #72 (M2): el motivo del rechazo de una fechaIngreso con forma AAAA-MM-DD que no existe, es
    futura (o, con hora, pasa de ahora + INGRESO_MARGEN_FUTURO_MIN) o queda a más de INGRESO_DIAS_ATRAS días atrás; si
    no, None. Revisión 2 (M2-a): una fecha no vacía que no es exactamente AAAA-MM-DD también se rechaza (antes
    «1900-01-01x» o «1900-1-1» quedaban crudas en los FECHA_*). Vacía = None (el que llama pone hoy). Diferencia
    deliberada: Diego 0b22283 la toma tal cual (svc_camas.gs) y fija con ella FECHA_INGRESO, FECHA_INICIO_* y los TS_*,
    que cuentan los días de estadía, VM y VA."""
    from .timeline import fecha_invalida   # timeline importa camas
    if not js.verdad(fecha_ingreso):
        return None
    f = js.texto(fecha_ingreso)
    if not _FECHA_ISO.fullmatch(f):
        return "La fecha de ingreso debe venir como AAAA-MM-DD."
    motivo = fecha_invalida(f, ahora)
    if motivo:
        return motivo
    hoy = date.fromisoformat(fechas.hoy(ahora))
    d = date.fromisoformat(f)
    if d > hoy:
        return f"La fecha de ingreso {f} está en el futuro."
    if (hoy - d).days > INGRESO_DIAS_ATRAS:
        return f"La fecha de ingreso {f} queda a más de {INGRESO_DIAS_ATRAS} días atrás."
    h = fechas.hora_valida(hora_ingreso)
    if h and ingreso_futuro(f + " " + h, ahora):
        return f"El ingreso {f} {h} está en el futuro."
    return None


def momento_ingreso(fecha_ingreso, hora_ingreso, *, ahora) -> str:
    """El TS_INGRESO de ingresarPaciente (Diego 7.20/7.26): con fecha AAAA-MM-DD y hora válida, esa fecha y hora
    exactas; si no, la hora pegada a «hoy o ayer» (_tsDesdeHora) o ahora. La fecha ya pasó por fecha_ingreso_invalida."""
    h = fechas.hora_valida(hora_ingreso)
    f = js.texto(fecha_ingreso) if js.verdad(fecha_ingreso) else ""
    if _FECHA_ISO.fullmatch(f) and h:
        return f + " " + h
    return ts_desde_hora(hora_ingreso, ahora=ahora) or fechas.ts(ahora)


def ingresar_paciente(datos: dict, ctx: "dict | None" = None, *, ahora, origen_celular: bool = False) -> dict:
    """ingresarPaciente(datos, ctx). `origen_celular` es el `datos.origen === 'CELULAR'` de Diego, pero solo lo pone el
    enlace del celular (kaptus_acciones): por /rce/api el cliente no puede dejar la marca de arrastre en FECHA_INGRESO
    (diferencia deliberada; la pantalla de Diego nunca la manda)."""
    errores = validar_payload_ingreso(datos)
    if errores:
        return err("Validación: " + "; ".join(errores), VALIDACION)
    sin_identificar = falta_identificacion(datos.get("rut"), datos.get("codHospital"))
    if sin_identificar:
        return sin_identificar
    if anoche := fecha_de_anoche(datos.get("fechaIngreso"), datos.get("horaIngreso"), ahora):
        datos = {**datos, "fechaIngreso": anoche}
    motivo_fecha = fecha_ingreso_invalida(datos.get("fechaIngreso"), datos.get("horaIngreso"), ahora=ahora)
    if motivo_fecha:   # rechazo y no «ahora»: caer en ahora dejaría una hora falsa (con la marca CELULAR, que manda)
        return err(motivo_fecha + " No se ingresó al paciente: corrige la fecha y hora de ingreso.", VALIDACION)
    ctx = ctx or {}

    def hacer():
        id_cama = js.texto(js.o(datos.get("idCama"), datos.get("ID_CAMA")))
        cama = repo.buscar("CAMAS_ESTADO", "ID_CAMA", id_cama)
        if not cama:
            return err(f'Cama "{id_cama}" no encontrada.', NO_ENCONTRADO)
        if config.es_verdadero(cama.get("OCUPADA")):
            return err(f"La cama {id_cama} ya está ocupada.", VALIDACION)
        repetido = ya_hospitalizado(datos.get("rut"), datos.get("codHospital"), id_cama)
        if repetido:
            return repetido

        nombre = js.recortar(s(js.o(datos.get("nombre"), datos.get("NOMBRE"), "")))
        edad = js.o(datos.get("edad"), datos.get("EDAD"), "")
        sexo = js.o(datos.get("sexo"), datos.get("SEXO"), "")
        talla = js.o(datos.get("talla"), datos.get("TALLA_CM"), "")
        # fechaIngreso ya pasó por fecha_ingreso_invalida: es AAAA-MM-DD exacta o vacía (hoy); nunca el texto crudo.
        fecha = js.texto(datos["fechaIngreso"]) if js.verdad(datos.get("fechaIngreso")) else fechas.hoy(ahora)
        via = js.o(datos.get("viaAerea"), "Natural")
        sop = js.o(datos.get("soporte"), "Ambiente")
        es_tot, es_tqt = via == "TOT", via == "TQT"
        tiene_va = es_tot or es_tqt or via in ("Full Face", "Oronasal")
        tiene_vm = sop in ("VM", "VNI")

        patient_id = ids.nuevo_uuid()
        cod = cod_unico(generar_cod_paciente(nombre, edad, fecha, ahora=ahora))
        momento = momento_ingreso(datos.get("fechaIngreso"), datos.get("horaIngreso"), ahora=ahora)
        # El ingreso del celular deja la marca de arrastre en FECHA_INGRESO: la evolución ya no la pisa; solo
        # coordinación la corrige. Un episodio nuevo nunca hereda marcas.
        corr_ing = (js.stringify([{"c": "FECHA_INGRESO", "a": "", "n": momento, "f": "CELULAR", "ts": fechas.ts(ahora)}])
                    if origen_celular else "")
        pi = calcular_pi(sexo, talla)

        # Primero se barre lo que el paciente anterior dejó pegado (camas que quedaron sucias antes del 10-dic).
        repo.actualizar("CAMAS_ESTADO", "ID_CAMA", id_cama, {**CAMA_RESTOS_EPISODIO,
            "OCUPADA": True, "STATUS_CAMA": "Ocupada", "PATIENT_ID": patient_id, "COD_PACIENTE": cod,
            "NOMBRE": nombre, "EDAD": edad, "SEXO": sexo, "TALLA_CM": talla,
            "RUT": rut_normal(js.o(datos.get("rut"), "")),
            "COD_HOSPITAL": js.recortar(s(datos.get("codHospital")))[:20],
            "RESIDENTE": js.recortar(s(datos.get("residente"))).upper()[:6],
            "PESO_IDEAL_KG": pi if js.verdad(pi) else "",
            "BARTHEL": js.o(datos.get("barthel"), ""), "ECF": js.o(datos.get("ecf"), ""),
            "DIAGNOSTICO": js.o(datos.get("diagnostico"), ""), "DIAG_REM": js.o(datos.get("diagRem"), ""),
            "AISLAMIENTO": config.es_verdadero(datos.get("aislamiento")),
            "AISL_MICRO": js.o(datos.get("aislMicro"), ""),
            "VIA_AEREA": via, "TOT_NUMERO": js.o(datos.get("totNum"), "") if es_tot else "",
            "TOT_CM_LABIO": js.o(datos.get("totCm"), "") if es_tot else "",
            "TQT_TIPO": js.o(datos.get("tqtTipo"), "") if es_tqt else "",
            "TQT_CALIBRE": js.o(datos.get("tqtCal"), "") if es_tqt else "",
            "SOPORTE": sop, "MODO": js.o(datos.get("modo"), "Sin soporte"),
            "FECHA_INGRESO": fecha, "FECHA_INICIO_VA": fecha if tiene_va else "",
            "FECHA_INICIO_SOPORTE": fecha if tiene_vm else "",
            "TS_INGRESO": momento,
            "TS_INICIO_VA": momento if tiene_va else "",
            "TS_INICIO_SOPORTE": momento if tiene_vm else "",
            "CORRECCIONES_JSON": corr_ing,
            "APACHE2": apache_norm(datos.get("apache2")),
            "FASE_JSON": js.o(datos.get("faseJson"), ""), "KTM_NIVEL": js.o(datos.get("ktmNivel"), ""),
            "KTM_SUSP": False,
            "FIRMA_KINE": js.o(ctx.get("firma"), datos.get("firmaKine"), ""), "AUTOR_EMAIL": js.o(ctx.get("email"), ""),
            "ULTIMO_TURNO_KEY": "",
        })

        agregar_hito_interno({
            "idCama": id_cama, "patientId": patient_id, "fecha": fecha, "turno": js.o(datos.get("turno"), "Dia"),
            "tipo": "ingreso", "texto": "Ingreso a UCI. Dx: " + js.texto(js.o(datos.get("diagnostico"), "Sin especificar")),
            "autor": js.o(ctx.get("firma"), ""), "autorEmail": js.o(ctx.get("email"), ""),
        }, ahora=ahora)
        return ok({"idCama": id_cama, "accion": "ingreso", "patientId": patient_id, "cod": cod,
                   "entidad": "CAMAS_ESTADO"})

    return con_candado("ingresarPaciente", hacer)


# ---------------------------------------------------------------------------
# Alta
# ---------------------------------------------------------------------------

def _interp_egreso(mrc, fss, dinamo, sexo) -> dict:
    """_interpEgreso: lectura de MRC, FSS-ICU y dinamometría con los cortes de CONFIG."""
    out = {"DAUCI": "", "MRC_INTERP": "", "FSS_INTERP": "", "DINAMO_INTERP": ""}
    n = js.numero
    m = flotante(mrc)
    if not math.isnan(m):
        c_dauci = flotante(config.valor("CORTE_MRC_DAUCI", "48"))
        c_sev = flotante(config.valor("CORTE_MRC_SEVERA", "36"))
        out["DAUCI"] = m < c_dauci
        out["MRC_INTERP"] = (f"DAUCI severa (<{n(c_sev)})" if m < c_sev
                             else f"DAUCI (<{n(c_dauci)})" if m < c_dauci
                             else f"Sin DAUCI (≥{n(c_dauci)})")
    f = flotante(fss)
    if not math.isnan(f):
        c_ind = flotante(config.valor("CORTE_FSS_INDEP", "27"))
        out["FSS_INTERP"] = ("Dependencia severa" if f <= 10 else "Dependencia moderada" if f <= 20
                             else "Asistencia mínima" if f < c_ind else f"Independencia funcional (≥{n(c_ind)})")
    d = flotante(dinamo)
    if not math.isnan(d) and sexo in ("M", "F"):
        corte = flotante(config.valor("CORTE_DINAMO_H" if sexo == "M" else "CORTE_DINAMO_M", "11" if sexo == "M" else "7"))
        out["DINAMO_INTERP"] = (f"DAUCI por dinamometría (<{n(corte)} kg)" if d < corte
                                else f"Normal (≥{n(corte)} kg)")
    return out


def _archivar_evoluciones_de_cama(id_cama, salida: "list | None" = None) -> int:
    """_archivarEvolucionesDeCama: las evoluciones de la cama pasan a EVOLUCIONES_ARCHIVO y salen de la hoja viva."""
    cama = js.texto(id_cama)
    restantes = leer_donde("EVOLUCIONES", "ID_CAMA", cama)
    if isinstance(salida, list):
        salida.extend(restantes)
    if not restantes:
        return 0
    for e in restantes:
        repo.insertar("EVOLUCIONES_ARCHIVO", {k: x for k, x in e.items() if x != ""})
    repo.borrar_filas("EVOLUCIONES", [fila for fila, celda in repo.columna("EVOLUCIONES", "ID_CAMA")
                                      if js.texto(celda) == cama])
    return len(restantes)


def _foto_desegreso(cama_antes, evos_archivadas, r_hito, id_archivo, id_cama, pid, ctx, *, ahora) -> str:
    """_fotoDesegreso: la instantánea (sin NOMBRE ni RUT) para «Deshacer egreso»; '' si no se puede."""
    json_ = motivo = ""
    try:
        cama = {k: x for k, x in (cama_antes or {}).items() if k not in ("NOMBRE", "RUT")}
        json_ = js.stringify({
            "v": 1, "ts": fechas.ahora_ts(ahora), "cama": cama,
            "evos": [{"id": s(e.get("ID_EVOLUCION")), "pid": s(e.get("PATIENT_ID"))} for e in (evos_archivadas or [])],
            "idHito": js.o((r_hito or {}).get("idHito"), ""),
        })
        if len(json_) > DESEGRESO_TOPE:
            motivo = f"instantánea de {len(json_)} caracteres (tope {DESEGRESO_TOPE})"
            json_ = ""
    except Exception as e:  # noqa: BLE001
        json_, motivo = "", f"no se pudo serializar: {type(e).__name__}"
    if not json_:
        auditoria.auditar(
            ahora, email=js.o((ctx or {}).get("email"), ""), firma=js.o((ctx or {}).get("firma"), ""),
            accion="ALTA_SIN_FOTO", entidad="ARCHIVO_PACIENTES", id_entidad=id_archivo, patient_id=pid or "",
            resumen=(f"Alta de la cama {id_cama} guardada SIN instantánea: este egreso NO se podrá deshacer · "
                     + motivo)[:500])
    return json_


def limpiar_cama_interno(id_cama) -> None:
    """_limpiarCamaInterno: deja la cama libre y sin nada del episodio que se va."""
    repo.actualizar("CAMAS_ESTADO", "ID_CAMA", js.texto(id_cama), {
        "OCUPADA": False, "STATUS_CAMA": "Libre", "PATIENT_ID": "", "COD_PACIENTE": "",
        "NOMBRE": "", "EDAD": "", "SEXO": "", "TALLA_CM": "", "PESO_IDEAL_KG": "", "BARTHEL": "", "ECF": "", "RUT": "",
        "COD_HOSPITAL": "", "RESIDENTE": "",
        "DIAGNOSTICO": "", "DIAG_REM": "", "AISLAMIENTO": False, "AISL_MICRO": "",
        "VIA_AEREA": "Natural", "TOT_NUMERO": "", "TOT_CM_LABIO": "", "TQT_TIPO": "", "TQT_CALIBRE": "",
        "SOPORTE": "Ambiente", "MODO": "Sin soporte",
        "FECHA_INGRESO": "", "FECHA_INICIO_VA": "", "FECHA_INICIO_SOPORTE": "",
        "TS_INGRESO": "", "TS_INICIO_VA": "", "TS_INICIO_SOPORTE": "",
        "FASE_JSON": "", "KTM_NIVEL": "", "KTM_SUSP": False, "FIRMA_KINE": "", "AUTOR_EMAIL": "",
        "TEXTO_EVO_DIA": "", "TEXTO_EVO_NOCHE": "", "ULTIMO_TURNO_KEY": "", "TIMELINE_JSON": "",
        "KTR_DIA": "", "KTM_DIA": "", "PROC_DIA": "", "FIRMA_DIA": "", "KEY_DIA": "",
        "KTR_NOCHE": "", "PROC_NOCHE": "", "FIRMA_NOCHE": "", "KEY_NOCHE": "",
        "CHARLSON": "", "INGRESO_TIPO": "",
        "CAT_KINE": "", "CAT_RESP_PJE": "", "CAT_MOTOR_PJE": "", "CAT_RESP_NIVEL": "", "CAT_MOTOR_NIVEL": "",
        "ULT_COOP": "", "ULT_MRC": "", "ULT_MRC_FECHA": "", "ULT_FSS": "", "ULT_FSS_FECHA": "", "ULT_DINAMO": "",
        "DISP_HME_FECHA": "", "DISP_HEPA_FECHA": "", "DISP_TC_FECHA": "", "DISP_HUMID_FECHA": "",
        "DISP_EDIT_JSON": "",
        "HISTORIA_ENTREGA": "", "HISTORIA_FIRMA": "", "HISTORIA_FECHA": "",
        "WEAN_PVE_JSON": "", "WEAN_CAND_PVE": False,
        "METAS_JSON": "", "TS_METAS": "", "VA_KAPTUS_JSON": "",
        # Diego 7.20: las marcas de coordinación (y la del celular) son del episodio que se va.
        "CORRECCIONES_JSON": "",
        **CAMA_RESTOS_EPISODIO,
    })


def _presente(x) -> bool:
    return x is not None and x != ""


def dar_alta_paciente(datos: dict, ctx: "dict | None" = None, *, ahora) -> dict:
    """darAltaPaciente(datos, ctx): archiva el episodio en ARCHIVO_PACIENTES y libera la cama."""
    ctx = ctx or {}

    def hacer():
        id_cama = js.texto(js.o(datos.get("idCama"), datos.get("ID_CAMA")))
        rc = obtener_cama(id_cama, ahora=ahora)
        if not rc["ok"]:
            return rc
        cama = rc["data"]
        if not config.es_verdadero(cama["OCUPADA"]):
            return err(f"La cama {id_cama} ya está libre.", VALIDACION)
        distinto = otro_paciente(datos.get("patientId"), cama, id_cama)
        if distinto:
            return distinto

        pid = cama["PATIENT_ID"]
        fecha_egreso = fechas.hoy(ahora)
        cama_antes = buscar_completa("CAMAS_ESTADO", "ID_CAMA", id_cama) or {}
        id_archivo = ids.nuevo_uid("ARCH", ahora)

        evos = leer_donde("EVOLUCIONES", "PATIENT_ID", pid) if js.verdad(pid) else []
        ktr_total = turnos_vm = turnos_ktm = turnos_ktmc = 0
        dias_vm_set, dias_va_set = set(), set()
        hubo_ext_prog = hubo_reintub = False
        for e in evos:
            ktr_total += js.entero(e["RESP_KTR_CANT"]) or 0
            if e["VENT_SOPORTE"] == "VM":
                turnos_vm += 1
            if config.es_verdadero(e["KTM_REALIZADA"]):
                turnos_ktm += 1
            if config.es_verdadero(e["KTM_SUSPENDIDA"]):
                turnos_ktmc += 1
            f = stat_iso(e["FECHA"])
            if not f:
                continue
            if e["VENT_SOPORTE"] == "VM" or e["VENT_SOPORTE_FINAL"] == "VM":
                dias_vm_set.add(f)
            va, va_f = s(e["VENT_VIA_AEREA"]), s(e["VENT_VIA_AEREA_FINAL"])
            if va in ("TOT", "TQT") or va_f in ("TOT", "TQT"):
                dias_va_set.add(f)
            if config.es_verdadero(e["EXT_OCURRIO"]) and s(e["EXT_TIPO"]) in ("protocolo", "sin_protocolo"):
                hubo_ext_prog = True
            if config.es_verdadero(e["EXT_REINTUB"]):
                hubo_reintub = True
        if js.verdad(pid) and leer_donde("REINTUBACIONES", "PATIENT_ID", pid):
            hubo_reintub = True

        ordenadas = sorted(evos, key=lambda e: js.texto(e["TURNO_KEY"]))
        ultimo = ordenadas[-1] if ordenadas else {}
        cama_vm, cama_va = js.entero(cama["DIAS_VM"]) or 0, js.entero(cama["DIAS_VA"]) or 0
        if _presente(ultimo.get("DIAS_VM")):
            dias_vm_tot = max(js.entero(ultimo["DIAS_VM"]) or 0, cama_vm)
        else:
            dias_vm_tot = max(len(dias_vm_set), cama_vm)
        if _presente(ultimo.get("DIAS_VA")):
            dias_va_tot = max(js.entero(ultimo["DIAS_VA"]) or 0, cama_va)
        else:
            dias_va_tot = max(len(dias_va_set), cama_va)

        ult = {}
        for e in ordenadas:
            for k in ("EVAL_T_FSS", "EVAL_T_MRC", "EVAL_T_DINAMO", "CPAX_TOTAL"):
                if _presente(e.get(k)):
                    ult[k] = e[k]
        fss_egr = js.o(datos.get("fssEgreso"), ult.get("EVAL_T_FSS"), "")
        mrc_egr = js.o(datos.get("mrcSsEgreso"), ult.get("EVAL_T_MRC"), "")
        din_egr = js.o(datos.get("dinamoEgreso"), ult.get("EVAL_T_DINAMO"), "")
        cpax_egr = js.o(ult.get("CPAX_TOTAL"), "")
        interp = _interp_egreso(mrc_egr, fss_egr, din_egr, cama["SEXO"])

        fila_archivo = {
            "ID_ARCHIVO": id_archivo, "PATIENT_ID": pid, "CAMA_ORIGEN": id_cama, "COD_PACIENTE": cama["COD_PACIENTE"],
            "FECHA_INGRESO": cama["FECHA_INGRESO"], "TS_INGRESO": js.o(cama["TS_INGRESO"], ""),
            "FECHA_EGRESO": fecha_egreso,
            "DIAS_TOTAL": cama["DIA_ESTADIA"], "DIAS_VM_TOTAL": dias_vm_tot, "DIAS_VA_TOTAL": dias_va_tot,
            "NOMBRE": cama["NOMBRE"], "EDAD": cama["EDAD"], "SEXO": cama["SEXO"], "RUT": js.o(cama["RUT"], ""),
            "DIAGNOSTICO": cama["DIAGNOSTICO"], "DIAG_REM": cama["DIAG_REM"],
            "MOTIVO_EGRESO": js.o(datos.get("motivoEgreso"), ""), "DESTINO_EGRESO": js.o(datos.get("destinoEgreso"), ""),
            "KTR_TOTAL": ktr_total, "TURNOS_VM": turnos_vm, "TURNOS_KTM": turnos_ktm, "TURNOS_KTMC": turnos_ktmc,
            "EXTUBACION_OK": (config.es_verdadero(datos["extubacionOk"]) if "extubacionOk" in datos
                              else (hubo_ext_prog and not hubo_reintub)),
            "REINTUBACION": config.es_verdadero(datos["reintubacion"]) if "reintubacion" in datos else hubo_reintub,
            "BARTHEL_INGRESO": cama["BARTHEL"], "BARTHEL_EGRESO": js.o(datos.get("barthelEgreso"), ""),
            "FSS_EGRESO": fss_egr, "MRC_SS_EGRESO": mrc_egr,
            "DINAMO_EGRESO": din_egr, "CPAX_EGRESO": cpax_egr,
            "DAUCI": interp["DAUCI"], "MRC_INTERP": interp["MRC_INTERP"],
            "FSS_INTERP": interp["FSS_INTERP"], "DINAMO_INTERP": interp["DINAMO_INTERP"],
            "FIRMA_RESPONSABLE": js.o(ctx.get("firma"), datos.get("firmaKine"), ""),
            "AUTOR_EMAIL": js.o(ctx.get("email"), ""),
            "OBSERVACIONES": js.o(datos.get("observaciones"), ""), "TIMELINE_JSON": js.o(cama["TIMELINE_JSON"], "[]"),
            "APNEA_JSON": js.o(datos.get("apneaJson"), ""), "BDT_JSON": js.o(datos.get("bdtJson"), ""),
            "FASE_FINAL": js.o(datos.get("faseFinal"), ""),
            "APACHE2": cama["APACHE2"] if _presente(cama["APACHE2"]) else apache_norm(datos.get("apache2")),
        }

        r_hito = agregar_hito_interno({
            "idCama": id_cama, "patientId": pid, "fecha": fecha_egreso, "turno": js.o(datos.get("turno"), "Dia"),
            "tipo": "egreso", "texto": "Alta de UCI. Motivo: " + js.texto(js.o(datos.get("motivoEgreso"), "Sin especificar")),
            "autor": js.o(ctx.get("firma"), ""), "autorEmail": js.o(ctx.get("email"), ""),
        }, ahora=ahora)

        evos_archivadas = []
        _archivar_evoluciones_de_cama(id_cama, evos_archivadas)
        fila_archivo["DESEGRESO_JSON"] = _foto_desegreso(cama_antes, evos_archivadas, r_hito, id_archivo, id_cama,
                                                         pid, ctx, ahora=ahora)
        repo.insertar("ARCHIVO_PACIENTES", fila_archivo)

        limpiar_cama_interno(id_cama)
        try:
            for vm in leer_todos("VENTILADORES"):
                if (config.es_verdadero(vm["ACTIVO"]) and vm["UBIC_TIPO"] == "CAMA"
                        and js.texto(vm["UBIC_DETALLE"]) == id_cama and config.es_verdadero(vm["EN_USO"])):
                    repo.actualizar("VENTILADORES", "ID_VM", vm["ID_VM"], {"EN_USO": False})
        except Exception as e:  # noqa: BLE001 — Diego: Logger.log y sigue
            registro_log.warning("Alta: no se pudo dejar sin uso el equipo de la cama (%s)", type(e).__name__)
        return ok({"idCama": id_cama, "accion": "alta", "fecha": fecha_egreso, "patientId": pid,
                   "idArchivo": id_archivo, "entidad": "ARCHIVO_PACIENTES"})

    return con_candado("darAltaPaciente", hacer)


# ---------------------------------------------------------------------------
# Traslado a cama vacía
# ---------------------------------------------------------------------------

_CAMA_EN_ID = re.compile(r"^CAMA_[^_]+_")


def _reetiquetar_episodio_a_cama(patient_id, id_cama_nueva) -> None:
    """_reetiquetarEpisodioACama: EVOLUCIONES (ID_CAMA e ID_EVOLUCION) y TIMELINE (ID_CAMA) a la cama nueva."""
    if not js.verdad(patient_id):
        return
    pid, nueva = js.texto(patient_id), js.texto(id_cama_nueva)
    for hoja in ("EVOLUCIONES", "TIMELINE"):
        for fila, celdas in repo.leer_con_fila(hoja):
            if js.texto(celdas.get("PATIENT_ID", "")) != pid:
                continue
            celdas["ID_CAMA"] = nueva
            if hoja == "EVOLUCIONES":
                id_evo = _CAMA_EN_ID.sub(lambda _: "CAMA_" + nueva + "_", s(celdas.get("ID_EVOLUCION")), count=1)
                celdas["ID_EVOLUCION"] = id_evo or ("CAMA_" + nueva + "_" + js.texto(celdas.get("TURNO_KEY", "")))
            repo.escribir_fila(hoja, fila, celdas)


def mover_a_cama_vacia(id_origen, id_destino, ctx: "dict | None" = None, *, ahora, pid_origen=None) -> dict:
    """moverACamaVacia(idOrigen, idDestino, ctx): el paciente y su episodio pasan a una cama libre. `pid_origen` (A2):
    el paciente que la pantalla vio en el origen; el destino se exige libre bajo el candado."""
    ctx = ctx or {}

    def hacer():
        o_ = buscar_completa("CAMAS_ESTADO", "ID_CAMA", js.texto(id_origen))
        d_ = buscar_completa("CAMAS_ESTADO", "ID_CAMA", js.texto(id_destino))
        if not o_ or not d_:
            return err("Cama origen o destino no encontrada.", NO_ENCONTRADO)
        if not config.es_verdadero(o_["OCUPADA"]):
            return err("La cama origen está libre.", VALIDACION)
        if config.es_verdadero(d_["OCUPADA"]):
            return err("La cama destino no está libre.", VALIDACION)
        distinto = otro_paciente(pid_origen, o_, id_origen)
        if distinto:
            return distinto
        pid_o = s(o_["PATIENT_ID"])
        camp = dict(o_)
        camp["ID_CAMA"] = js.texto(id_destino)
        repo.actualizar("CAMAS_ESTADO", "ID_CAMA", js.texto(id_destino), camp)
        limpiar_cama_interno(js.texto(id_origen))
        _reetiquetar_episodio_a_cama(pid_o, id_destino)
        agregar_hito_interno({
            "idCama": id_destino, "patientId": pid_o, "fecha": fechas.hoy(ahora), "turno": "Dia", "tipo": "general",
            "texto": f"Traslado a Cama {js.texto(id_destino)} (desde {js.texto(id_origen)})",
            "autor": js.o(ctx.get("firma"), ""), "autorEmail": js.o(ctx.get("email"), ""),
        }, ahora=ahora)
        return ok({"accion": "mover_cama_vacia", "origen": id_origen, "destino": id_destino,
                   "patientId": o_["PATIENT_ID"]})

    return con_candado("moverACamaVacia", hacer)


# ---------------------------------------------------------------------------
# Historia de entrega e identificación (svc_kaptus.gs)
# ---------------------------------------------------------------------------

_LETRAS = "A-Za-zÁÉÍÓÚÑáéíóúñü"
# _RE_RUT_TEXTO = /\b\d{1,2}\.?\d{3}\.?\d{3}\s*-?\s*[\dkK]\b/g  (\d y \b de JS son ASCII; \s es Unicode)
_RE_RUT_TEXTO = re.compile(r"(?<![A-Za-z0-9_])[0-9]{1,2}\.?[0-9]{3}\.?[0-9]{3}\s*-?\s*[0-9kK](?![A-Za-z0-9_])")


def historia_anonima(texto, cama: "dict | None") -> str:
    """_historiaAnonima: quita el nombre (completo y cada parte de 3+ letras → «Paciente») y cualquier RUT."""
    t = re.sub(r"\r\n?", "\n", s(texto))
    t = _RE_RUT_TEXTO.sub("", t)
    nombre = js.recortar(s((cama or {}).get("NOMBRE")))
    if nombre:
        t = re.sub(re.escape(nombre), "Paciente", t, flags=re.IGNORECASE)
        for parte in [p for p in nombre.split() if len(p) >= 3]:
            patron = "(^|[^" + _LETRAS + "])" + re.escape(parte) + "(?=\\Z|[^" + _LETRAS + "])"
            t = re.sub(patron, lambda m: m.group(1) + "Paciente", t, flags=re.IGNORECASE)
        t = re.sub(r"Paciente(\s+Paciente)+", "Paciente", t)
    t = re.sub(r",\s*,", ",", t)
    t = re.sub(r"[ \t]+\n", "\n", t)
    t = re.sub(r"\n{3,}", "\n\n", t)
    return js.recortar(t)


def guardar_historia_entrega(datos: dict, ctx: "dict | None" = None, *, ahora) -> dict:
    """guardarHistoriaEntrega({idCama, texto, firma}): texto vacío la borra. Devuelve el texto ya anonimizado."""
    datos = datos or {}

    def hacer():
        id_cama = s(datos.get("idCama"))
        cama = repo.buscar("CAMAS_ESTADO", "ID_CAMA", id_cama)
        if not cama or not config.es_verdadero(cama.get("OCUPADA")):
            return err("La cama no tiene paciente.", VALIDACION)
        distinto = otro_paciente(datos.get("patientId"), cama, id_cama)
        if distinto:
            return distinto
        firma = js.recortar(s(datos.get("firma"))).upper()[:8]
        texto = historia_anonima(datos.get("texto"), cama)
        if len(texto) > HISTORIA_MAX:
            return err(f"La historia pasa de {HISTORIA_MAX} letras: acórtala.", VALIDACION)
        hoy = fechas.hoy(ahora)
        repo.actualizar("CAMAS_ESTADO", "ID_CAMA", id_cama, {
            "HISTORIA_ENTREGA": texto, "HISTORIA_FIRMA": firma if texto else "", "HISTORIA_FECHA": hoy if texto else "",
        })
        return ok({"idCama": id_cama, "texto": texto, "firma": firma if texto else "", "fecha": hoy if texto else ""})

    return con_candado("guardarHistoriaEntrega", hacer)


def guardar_identificacion(datos: dict, ctx: "dict | None" = None, *, ahora) -> dict:
    """guardarIdentificacion: escribe SOLO la identificación del episodio en CAMAS_ESTADO. Diferencia deliberada: el RUT
    se corrige, no se vacía (`vaciado_de_identificacion`)."""
    datos = datos or {}

    def hacer():
        id_cama = s(datos.get("idCama"))
        cama = buscar_completa("CAMAS_ESTADO", "ID_CAMA", id_cama)
        if not cama or not config.es_verdadero(cama["OCUPADA"]):
            return err("La cama no tiene paciente.", VALIDACION)
        distinto = otro_paciente(datos.get("patientId"), cama, id_cama)
        if distinto:
            return distinto
        nombre = js.recortar(s(datos.get("nombre")))[:80]
        # Sin la clave `rut` no se toca (como `codHospital`); vacío es querer borrarlo.
        rut = _GUIONES.sub("-", js.recortar(s(datos["rut"] if "rut" in datos else cama["RUT"])))
        edad = js.recortar(js.texto(datos["edad"]) if datos.get("edad") is not None else "")
        sexo = js.recortar(s(datos.get("sexo")))
        diag = js.recortar(s(datos.get("diagnostico")))[:200]
        if not nombre:
            return err("El nombre no puede quedar vacío.", VALIDACION)
        if rut and "rut" in datos and not rut_identifica(rut):
            return err("El RUT no es válido (revisa el dígito verificador).", VALIDACION)
        vaciado = vaciado_de_identificacion(cama, rut, datos["codHospital"] if "codHospital" in datos
                                            else cama["COD_HOSPITAL"])
        if vaciado:
            return vaciado
        if edad and not (re.fullmatch(r"[0-9]{1,3}", edad) and int(edad) <= 120):
            return err("Revisa la edad.", VALIDACION)
        if sexo and sexo not in ("M", "F"):
            return err("Sexo: M o F.", VALIDACION)
        # Diego 7.33 (16-dic-2026): la talla también se corrige aquí; vacía no se toca (como la edad).
        talla = js.recortar(js.texto(datos["talla"]) if datos.get("talla") is not None else "").replace(",", ".", 1)
        if talla and not (re.fullmatch(r"[0-9]{2,3}(\.[0-9])?", talla) and 100 <= float(talla) <= 230):
            return err("Revisa la talla (100 a 230 cm).", VALIDACION)
        cambios = {"NOMBRE": nombre, "RUT": rut, "DIAGNOSTICO": diag}
        if "codHospital" in datos:
            cambios["COD_HOSPITAL"] = js.recortar(s(datos["codHospital"]))[:20]
        if "residente" in datos:
            cambios["RESIDENTE"] = js.recortar(s(datos["residente"])).upper()[:6]
        if edad:
            cambios["EDAD"] = int(edad)
        if sexo:
            cambios["SEXO"] = sexo
        if talla:
            cambios["TALLA_CM"] = numero_js(float(talla))
        if talla or sexo:
            # El peso ideal sale de sexo y talla: si cambia cualquiera de los dos, se recalcula.
            pi = calcular_pi(js.o(cambios.get("SEXO"), cama["SEXO"]),
                             cambios["TALLA_CM"] if "TALLA_CM" in cambios else cama["TALLA_CM"])
            if js.verdad(pi):
                cambios["PESO_IDEAL_KG"] = pi
        if rut_identifica(cama["RUT"]) and rut_para_comparar(rut) != rut_para_comparar(cama["RUT"]):
            # Un RUT corregido aquí tampoco lo deshace una evolución abierta antes (como los que corrige Coordinación).
            # La marca no lleva los RUT: esta columna no va cifrada.
            from . import coordinacion
            cambios["CORRECCIONES_JSON"] = js.stringify(coordinacion.correcciones(cama) + [
                {"c": "RUT", "a": "otro RUT", "n": "corregido con ✏️", "f": js.o((ctx or {}).get("firma"), ""), "ts": fechas.ts(ahora)}])
        repo.actualizar("CAMAS_ESTADO", "ID_CAMA", id_cama, cambios)
        return ok({
            "idCama": id_cama, "nombre": nombre, "rut": rut,
            "edad": cambios["EDAD"] if "EDAD" in cambios else cama["EDAD"],
            "sexo": js.o(cambios.get("SEXO"), cama["SEXO"]), "diagnostico": diag,
            "codHospital": cambios["COD_HOSPITAL"] if "COD_HOSPITAL" in cambios else js.o(cama["COD_HOSPITAL"], ""),
            "residente": cambios["RESIDENTE"] if "RESIDENTE" in cambios else js.o(cama["RESIDENTE"], ""),
            "talla": cambios["TALLA_CM"] if "TALLA_CM" in cambios else js.o(cama["TALLA_CM"], ""),
            "pesoIdeal": cambios["PESO_IDEAL_KG"] if "PESO_IDEAL_KG" in cambios else js.o(cama["PESO_IDEAL_KG"], ""),
        })

    return con_candado("guardarIdentificacion", hacer)
