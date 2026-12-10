"""La dotación del celular: hoja MOVIL_USUARIOS (`correo | sal | hashPin | nombre | turno | rol | museo | tester |
admin`; sal y hashPin no se copian a la base). Porta `mov_normalizarCorreo`, `mov_filaUsuario`,
`mov_leerDotacion`, `mov_autorSoloLectura_` y `mov_inicialesRce_` de svc_movil.gs."""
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


def leer_dotacion() -> list:
    """mov_leerDotacion: [{correo, nombre, turno, rol, museo, tester}] sin las filas sin «@» o sin nombre; turno y
    rol en mayúsculas; museo y tester verdaderos con TRUE, SI, SÍ o 1. Nunca la sal ni el hash."""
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
            "museo": museo in _SI, "tester": tester in _SI,
        })
    return lista


def medicos() -> set:
    return {u["correo"] for u in leer_dotacion() if u["rol"].startswith("MED") or u["rol"].startswith("MÉD")}


def _lista(x) -> list:
    return x if isinstance(x, list) else []


def autor_solo_lectura(cuerpo: dict) -> str:
    """mov_autorSoloLectura_: el correo del primer autor del lote que es médico (rol MED…/MÉD…), o "".
    Mira `rutAutor || rutTitular || autor` de cada registro y `autor` de cada ítem de `paraRce`."""
    m = medicos()
    if not m:
        return ""
    for tabla in ("episodios", "controles", "eventos", "apk"):
        for f in _lista(cuerpo.get(tabla)):
            if not isinstance(f, dict):
                continue
            a = correo_normal(js.o(f.get("rutAutor"), f.get("rutTitular"), f.get("autor"), ""))
            if a and a in m:
                return a
    for it in _lista(cuerpo.get("paraRce")):
        x = correo_normal(it.get("autor", "") if isinstance(it, dict) else "")
        if x and x in m:
            return x
    return ""


def es_medico(correo) -> bool:
    """El atajo que usan ingresoRce, egresoRce y altaEquipo: `mov_autorSoloLectura_({eventos:[{autor:correo}]})`."""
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
