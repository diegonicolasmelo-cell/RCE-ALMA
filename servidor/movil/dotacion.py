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


def _autor(f: dict) -> str:
    return correo_normal(js.o(f.get("rutAutor"), f.get("rutTitular"), f.get("autor"), ""))


# El orden de `todas` en mov_rechazoPorPerfil_: el detalle de la auditoría es la primera tabla que calza.
_TABLAS_SUPERVISION = ("episodios", "controles", "apk", "eventos", "paraRce")


def rechazo_supervision(cuerpo: dict) -> "tuple | None":
    """El bloque de Supervisión de mov_rechazoPorPerfil_ (svc_movil.gs l. 603-610): (autor, tabla) del primer registro
    del lote cuyo `rutAutor || rutTitular || autor` es de Supervisión, recorriendo episodios, controles, apk, eventos
    y paraRce; o None. Va antes que la regla del médico."""
    s = supervision()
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


def autor_solo_lectura(cuerpo: dict) -> str:
    """mov_autorSoloLectura_: el correo del primer autor del lote que es médico (rol MED…/MÉD…) o de Supervisión
    (SUPERV…, 9-dic-2026), o "". Mira `rutAutor || rutTitular || autor` de cada registro y `autor` de cada ítem de
    `paraRce`."""
    m = medicos() | supervision()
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
    Pese al nombre, desde el 9-dic-2026 también es verdadero para Supervisión (como en svc_movil.gs)."""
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
