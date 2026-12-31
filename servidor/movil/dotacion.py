"""La dotación del celular: hoja MOVIL_USUARIOS (`correo | sal | hashPin | nombre | turno | rol | museo | tester |
admin`; sal y hashPin no se copian a la base). Porta `mov_normalizarCorreo`, `mov_filaUsuario`,
`mov_leerDotacion`, `mov_esSi_`, `mov_autorSoloLectura_`, el bloque de Supervisión de `mov_rechazoPorPerfil_` y
`mov_inicialesRce_` de svc_movil.gs (RCE-KINE 891edfa; `admin` y `mov_esSi_` según 0b22283, l. 367-399). El rol
sale SIEMPRE de esta hoja del servidor, nunca de lo que diga el pedido."""
import re
import unicodedata

from rce.logica import js, repo

HOJA = "MOVIL_USUARIOS"
_SI = ("TRUE", "SI", "SÍ", "1")
_TILDES = re.compile("[̀-ͯ]")


def correo_normal(c) -> str:
    """mov_normalizarCorreo: String(c || "").trim().toLowerCase()."""
    return js.recortar(js.texto(js.o(c, ""))).lower()


def fila_usuario(correo) -> "str | None":
    """mov_filaUsuario: el correo normalizado si está en la hoja (la primera fila que calza), o None."""
    buscado = correo_normal(correo)
    if not buscado:
        return None
    for fila, celda in repo.columna(HOJA, "correo"):
        if correo_normal(celda) == buscado:
            return buscado
    return None


def correos() -> set:
    """Todos los correos de la hoja, normalizados, en una sola consulta (los mismos que encuentra `fila_usuario`)."""
    return {correo_normal(celda) for _, celda in repo.columna(HOJA, "correo")} - {""}


def es_si(x) -> bool:
    """mov_esSi_ (svc_movil.gs l. 381-385): `true`, o el texto recortado en mayúsculas TRUE, SI, SÍ o 1."""
    if x is True:
        return True
    return js.recortar(js.texto("" if x is None else x)).upper() in _SI


def ficha(correo) -> "dict | None":
    """mov_filaUsuario (svc_movil.gs l. 367-379) sin sal ni hash: {correo, nombre, rol, admin} de la PRIMERA fila
    cuyo correo normalizado calza (aunque no tenga nombre ni «@», como Diego), o None. Rol recortado en mayúsculas;
    admin con mov_esSi_. Es lo que miran el pase y la auditoría: siempre la hoja del servidor, nunca el pedido."""
    buscado = correo_normal(correo)
    if not buscado:
        return None
    for celdas in repo.leer(HOJA):
        if correo_normal(celdas.get("correo", "")) == buscado:
            return {"correo": buscado, "nombre": js.recortar(js.texto(js.o(celdas.get("nombre", ""), ""))),
                    "rol": js.recortar(js.texto(js.o(celdas.get("rol", ""), ""))).upper(),
                    "admin": es_si(celdas.get("admin", ""))}
    return None


def leer_dotacion() -> list:
    """mov_leerDotacion: [{correo, nombre, turno, rol, museo, tester, admin}] sin las filas sin «@» o sin nombre;
    turno y rol en mayúsculas; museo y tester verdaderos con TRUE, SI, SÍ o 1; admin con mov_esSi_ (columna I, 9-dic-
    2026: quién ve la 🛡️ Auditoría; la app solo la usa para mostrar el botón, el servidor la vuelve a exigir). Nunca
    la sal ni el hash."""
    lista = []
    for celdas in repo.leer(HOJA):
        correo = correo_normal(celdas.get("correo", ""))
        nombre = js.recortar(js.texto(js.o(celdas.get("nombre", ""), "")))
        if "@" not in correo or not nombre:
            continue
        museo = js.recortar(js.texto(celdas.get("museo", ""))).upper()
        tester = js.recortar(js.texto(celdas.get("tester", ""))).upper()
        lista.append({
            "correo": correo, "nombre": nombre,
            "turno": js.recortar(js.texto(js.o(celdas.get("turno", ""), ""))).upper(),
            "rol": js.recortar(js.texto(js.o(celdas.get("rol", ""), ""))).upper(),
            "museo": museo in _SI, "tester": tester in _SI, "admin": es_si(celdas.get("admin", "")),
        })
    return lista


def medicos() -> set:
    return {u["correo"] for u in leer_dotacion() if u["rol"].startswith("MED") or u["rol"].startswith("MÉD")}


def supervision() -> set:
    """Supervisión (Enfermería, 9-dic-2026): rol SUPERV… de la dotación. Mira el registro y no sube nada clínico."""
    return {u["correo"] for u in leer_dotacion() if u["rol"].startswith("SUPERV")}


def _es_rol_tens(rol: str) -> bool:
    return rol.startswith("TENS")


def tens() -> set:
    """TENS (PRD_TENS_EN_RCE_KAPTUS R2, R13, 21-dic-2026): los correos cuya PRIMERA fila en la dotación tiene un rol
    TENS… (recortado, en mayúsculas), como el pase y `ficha`. Una segunda fila no cambia el rol de nadie: ni lo
    vuelve TENS ni le quita lo de TENS. Con el control por perfil cuenta como Supervisión: no sube nada clínico."""
    primeras: dict = {}
    for celdas in repo.leer(HOJA):
        correo = correo_normal(celdas.get("correo", ""))
        if correo and correo not in primeras:
            primeras[correo] = js.recortar(js.texto(js.o(celdas.get("rol", ""), ""))).upper()
    return {c for c, rol in primeras.items() if _es_rol_tens(rol)}


def es_tens(correo) -> bool:
    """Verdadero si la primera fila del correo en la dotación del servidor tiene rol TENS…; nunca lo que diga el
    pedido."""
    f = ficha(correo)
    return bool(f) and _es_rol_tens(f["rol"])


def _solo_lectura() -> set:
    """Quienes no suben nada clínico de kinesiología: Supervisión y TENS."""
    return supervision() | tens()


def _autor(f: dict) -> str:
    return correo_normal(js.o(f.get("rutAutor"), f.get("rutTitular"), f.get("autor"), ""))


# El orden de `todas` en mov_rechazoPorPerfil_: el detalle de la auditoría es la primera tabla que calza.
_TABLAS_SUPERVISION = ("episodios", "controles", "apk", "eventos", "paraRce")


def rechazo_supervision(cuerpo: dict) -> "tuple | None":
    """El bloque de Supervisión de mov_rechazoPorPerfil_ (svc_movil.gs l. 603-610): (autor, tabla) del primer registro
    del lote cuyo `rutAutor || rutTitular || autor` es de Supervisión, recorriendo episodios, controles, apk, eventos
    y paraRce; o None. Va antes que la regla del médico. Desde el 21-dic-2026 también cuenta el rol TENS (`tens`)."""
    s = _solo_lectura()
    if not s:
        return None
    for tabla in _TABLAS_SUPERVISION:
        for f in _lista(cuerpo.get(tabla)):
            if isinstance(f, dict):
                a = _autor(f)
                if a and a in s:
                    return a, tabla
    return None


def _lista(x) -> list:
    return x if isinstance(x, list) else []


# Escalas que solo completa el médico (svc_movil.gs l. 588-591, espejo de ESCALAS_SOLO_MEDICO de la app) y desde
# cuándo una de ellas firmada por otro perfil se rechaza (lo anterior queda como estaba).
ESCALAS_SOLO_MEDICO = ("APACHE_II", "SOFA", "CHARLSON")
CORTE_SOLO_MEDICO = "2026-12-07T00:00:00.000Z"


def es_solo_medico(ev) -> bool:
    """mov_esSoloMedico_ (l. 593-595): evento de historia clínica (HISTORIA_MEDICA) o de una de las tres escalas
    del médico (EVALUACION_PUNTUAL con escala APACHE_II, SOFA o CHARLSON). Igualdad estricta, como `===`."""
    if not isinstance(ev, dict):
        return False
    tipo = ev.get("tipo")
    return tipo == "HISTORIA_MEDICA" or (
        tipo == "EVALUACION_PUNTUAL" and js.texto(js.o(ev.get("escala"), "")) in ESCALAS_SOLO_MEDICO)


def rechazo_por_perfil(cuerpo: dict) -> "dict | None":
    """mov_rechazoPorPerfil_ (svc_movil.gs l. 597-636, RCE-KINE 0b22283): None si el lote vale; si no,
    {error, autor, detalle}. En este orden:
    1. Supervisión: cualquier registro suyo en episodios, controles, apk, eventos o paraRce → SOLO_LECTURA (tabla).
    2. Médico en episodios, controles o apk → SOLO_LECTURA (tabla).
    3. Cada evento, en orden: del médico y no de los suyos → SOLO_LECTURA (tipo); de los suyos, no del médico y
       registrado desde el corte → SOLO_MEDICO («tipo escala»).
    4. paraRce: ítem cuyo `autor` (solo ese campo) es médico y cuyo evento no es EVALUACION → SOLO_LECTURA
       («paraRce <evento o tipo>»).
    El rol sale de la dotación del servidor; con MOVIL_EXIGIR_SESION los autores ya se compararon con la sesión."""
    superv = rechazo_supervision(cuerpo)
    if superv:
        return {"error": "SOLO_LECTURA", "autor": superv[0], "detalle": superv[1]}
    meds = medicos()
    for tabla in ("episodios", "controles", "apk"):
        for f in _lista(cuerpo.get(tabla)):
            a = _autor(f) if isinstance(f, dict) else ""
            if a and a in meds:
                return {"error": "SOLO_LECTURA", "autor": a, "detalle": tabla}
    for ev in _lista(cuerpo.get("eventos")):
        ev = ev if isinstance(ev, dict) else {}
        au = _autor(ev)
        solo_med = es_solo_medico(ev)
        del_medico = bool(au) and au in meds
        if del_medico and not solo_med:
            return {"error": "SOLO_LECTURA", "autor": au, "detalle": js.texto(js.o(ev.get("tipo"), ""))}
        if solo_med and not del_medico and not js.menor(js.texto(js.o(ev.get("registradoEn"), "")),
                                                        CORTE_SOLO_MEDICO):
            return {"error": "SOLO_MEDICO", "autor": au,
                    "detalle": js.texto(js.o(ev.get("tipo"), "")) + " " + js.texto(js.o(ev.get("escala"), ""))}
    for it in _lista(cuerpo.get("paraRce")):
        it = it if isinstance(it, dict) else {}
        ar = correo_normal(js.o(it.get("autor"), ""))
        if ar and ar in meds and js.texto(js.o(it.get("evento"), "")) != "EVALUACION":
            return {"error": "SOLO_LECTURA", "autor": ar,
                    "detalle": "paraRce " + js.texto(js.o(it.get("evento"), it.get("tipo"), ""))}
    return None


def autor_solo_lectura(cuerpo: dict) -> str:
    """mov_autorSoloLectura_: el correo del primer autor del lote que es médico (rol MED…/MÉD…) o de Supervisión
    (SUPERV…, 9-dic-2026), o "". Mira `rutAutor || rutTitular || autor` de cada registro y `autor` de cada ítem de
    `paraRce`. Desde el 21-dic-2026 también TENS (primera fila, `tens`)."""
    m = medicos() | _solo_lectura()
    if not m:
        return ""
    for tabla in ("episodios", "controles", "eventos", "apk"):
        for f in _lista(cuerpo.get(tabla)):
            if not isinstance(f, dict):
                continue
            a = _autor(f)
            if a and a in m:
                return a
    for it in _lista(cuerpo.get("paraRce")):
        x = correo_normal(it.get("autor", "") if isinstance(it, dict) else "")
        if x and x in m:
            return x
    return ""


def es_medico(correo) -> bool:
    """El atajo que usan ingresoRce, egresoRce y altaEquipo: `mov_autorSoloLectura_({eventos:[{autor:correo}]})`.
    Pese al nombre, desde el 9-dic-2026 también es verdadero para Supervisión (como en svc_movil.gs) y desde el
    21-dic-2026 para TENS."""
    return bool(autor_solo_lectura({"eventos": [{"autor": correo}]}))


def iniciales_rce(nombre) -> str:
    """mov_inicialesRce_: primera letra de nombre y dos apellidos («Kine Inventada Prueba» → KIP), sin tildes."""
    partes = [p for p in re.split(r"\s+", js.recortar(js.texto(js.o(nombre, "")))) if p]
    if not partes:
        return ""
    sel = [partes[0], partes[-2], partes[-1]] if len(partes) >= 3 else partes
    letras = unicodedata.normalize("NFD", "".join(p[0] for p in sel))
    return _TILDES.sub("", letras).upper()


def usuario_de(correo) -> "dict | None":
    """La entrada de la dotación con ese correo (la primera), o None."""
    buscado = correo_normal(correo)
    return next((u for u in leer_dotacion() if u["correo"] == buscado), None)


def firma_de(correo) -> str:
    """Las iniciales de quien tiene ese correo en la dotación, o "" (como el `try { … u.nombre … }` de cada acción)."""
    u = usuario_de(correo)
    return iniciales_rce(u["nombre"]) if u else ""
