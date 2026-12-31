"""Quién hizo lo que llega del celular y de qué paciente es, para la bitácora (decisión de Manuel, 13-dic-2026).

Diferencia deliberada con Diego, que anota todo lo del celular como «pulse»/KAPTUS y sin paciente. Las columnas de
AUDIT_LOG y MOVIL_AUDITORIA son las mismas; cambia lo que se escribe en ellas:
- la persona: su correo si lo respalda su sesión; `declarado:<correo>` si solo lo dice el teléfono. Si quien subió no es
  quien firmó, el texto de la línea nombra a los dos;
- el paciente: cama y PATIENT_ID.
Nunca nombre, RUT ni textos clínicos: solo identificadores, tipos de registro y conteos. Lo que manda el teléfono se copia
solo si tiene la forma de lo que dice ser.

Cuántas líneas: un lote de un solo paciente y autor deja UNA (la de siempre, con las columnas llenas). Con varios, la del
total más una por paciente y autor, hasta MAX_LINEAS; lo que pase de ahí va resumido en una última."""
import re
from collections import Counter
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field

from . import auditoria, js

DECLARADO = "declarado:"
SIN_AUTOR = "no declarado"
VARIOS = "varios autores"   # la línea que junta lo de más de uno: cada cual va nombrado en el texto
MAX_LINEAS = 30
MAX_IDS = 40_000     # caracteres: una celda de la planilla (el espejo) admite 50 000
FUERA_DEL_INVENTARIO = " no está en el inventario del RCE"
CORTE = " · autor: "  # lo de antes es el texto de Diego
_CORREO = re.compile(r"[a-z0-9._%+ñ-]{1,64}@[a-z0-9.-]{1,180}")
_RUT = re.compile(r"(?<![0-9])[0-9]{1,2}\.?[0-9]{3}\.?[0-9]{3}\s*-?\s*[0-9kK](?![0-9])")
ID_ILEGIBLE = "(id no válido)"
# Los ids que genera la app: `nuevoId` (src/app/util.ts) es un UUID o, sin crypto, `id-<hora>-<azar>` en base 36; los demás
# se arman con él: automaticos.ts, repositorio.ts (auto-eq), para-rce.ts (alta), nube.ts (#versión) y reflejoRce.ts (rce-…).
# Los `…-rce-…` son las marcas de Coordinación que baja `leer` (movil/enlace.py).
_UUID = r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}"
_BASE = rf"(?:rce-)?(?:{_UUID}|id-[a-z][0-9a-z]{{7,8}}-[0-9a-z]{{1,8}})"
_PID = re.compile(_UUID)
_FORMAS_DE_ID = (re.compile(rf"(?:alta-|auto-eq-)?{_BASE}(?:-(?:sed|dva|bnm))?(?:#[0-9]{{1,13}})?"),
                 re.compile(rf"rce-f-{_BASE}-(?:HME|HEPA|TRACHCARE)-[0-9]{{4}}-[0-9]{{2}}-[0-9]{{2}}"),
                 re.compile(r"(?:corr|anul|ajus)-rce-(?:corr|anul)[a-z][0-9a-z]{7,12}"))
_UN_UUID = re.compile(_UUID)


@dataclass(frozen=True)
class Sube:
    """Quién mandó algo desde el celular: `sesion` es si lo respalda una sesión o solo lo declara el teléfono."""
    correo: str = ""
    sesion: bool = False


NADIE = Sube()
_sube: ContextVar = ContextVar("quien_sube", default=NADIE)


@contextmanager
def subiendo(sube: Sube):
    """Durante una petición del celular, quién la manda."""
    ficha = _sube.set(sube)
    try:
        yield
    finally:
        _sube.reset(ficha)


def quien_sube() -> Sube:
    return _sube.get()


def con_sube(it, sube: Sube):
    """El ítem con quién lo subió. Pisa siempre lo que traiga con ese nombre: no lo puede poner el teléfono."""
    return {**it, "_sube": sube} if isinstance(it, dict) else it


def sube_de(it) -> Sube:
    sube = it.get("_sube") if isinstance(it, dict) else None
    return sube if isinstance(sube, Sube) else NADIE


def correo(x) -> str:
    """El correo normalizado, o "" si no tiene forma de correo o trae algo con forma de RUT (el campo también podría
    traer un RUT o un nombre; revisión M1 de la Etapa 2 de TENS: «12.345.678-5@x» no es un correo)."""
    c = js.recortar(js.texto(js.o(x, ""))).lower()
    return c if _CORREO.fullmatch(c) and not _con_rut(c) else ""


def _con_rut(t: str) -> bool:
    """¿Trae un RUT en alguna parte? Los UUID se sacan antes: sus cifras no lo son."""
    return _RUT.search(_UN_UUID.sub("·", t)) is not None


def id_seguro(x) -> str:
    """El id, si es de los que genera la app."""
    t = js.texto(js.o(x, ""))
    if not t:
        return ""
    return t if any(f.fullmatch(t) for f in _FORMAS_DE_ID) and not _con_rut(t) else ID_ILEGIBLE


def pid_seguro(x) -> str:
    """Un PATIENT_ID que manda el teléfono: el RCE siempre los crea como UUID."""
    t = js.texto(js.o(x, ""))
    return t if _PID.fullmatch(t) and not _con_rut(t) else ""


def aviso_de_equipo(aviso: str) -> str:
    """El aviso sin el nombre que escribió el teléfono, si ese equipo no está en el inventario."""
    return "un equipo que" + FUERA_DEL_INVENTARIO if aviso.endswith(FUERA_DEL_INVENTARIO) else aviso


def sin_rut(texto) -> str:
    return _RUT.sub("#", js.texto(js.o(texto, "")))


def marca(sube: Sube) -> str:
    return "" if not sube.correo else sube.correo if sube.sesion else DECLARADO + sube.correo


def persona(autor, sube: Sube) -> tuple:
    """(lo que va en la columna de la persona, cómo se explica en el texto)."""
    if autor == VARIOS:
        return VARIOS, VARIOS
    autor = correo(autor)
    if autor and sube.sesion and sube.correo == autor:
        return autor, f"{autor} (con su sesión)"
    subio = f", lo subió {sube.correo} " + ("(con su sesión)" if sube.sesion else "(declarado)") \
        if sube.correo and sube.correo != autor else ""
    if autor:
        return DECLARADO + autor, f"{autor} (declarado por el teléfono, sin verificar){subio}"
    return marca(sube) or SIN_AUTOR, f"{SIN_AUTOR}{subio}"


@dataclass
class Grupo:
    """Lo de un paciente y un autor en un lote."""
    autor: str = ""
    sube: Sube = NADIE
    firma: str = ""
    cama: str = ""
    pid: str = ""
    episodio: str = ""   # la estadía del celular (MOVIL_*); en el RCE va el PATIENT_ID
    tipos: Counter = field(default_factory=Counter)
    ids: list = field(default_factory=list)

    def detalle(self) -> str:
        que = ", ".join(f"{n} {t}" for t, n in self.tipos.items())
        return " · ".join(x for x in (que, lista_de_ids(self.ids)) if x)


def lista_de_ids(ids: list) -> str:
    if not ids:
        return ""
    van, largo = [], 0
    for i in ids:
        largo += len(i) + 1
        if largo > MAX_IDS:
            break
        van.append(i)
    resto = len(ids) - len(van)
    return "ids: " + ",".join(van) + (f" y {resto} más" if resto else "")


def agrupar(hechos) -> list:
    """Grupos por (paciente, autor, quién subió), en orden de llegada. Cada hecho: dict con `autor`, `sube`, `firma`,
    `cama`, `pid`, `episodio`, `tipo` e `id` (`id_del_rce`: lo puso el RCE, no el teléfono)."""
    grupos = {}
    for h in hechos:
        autor, sube = correo(h.get("autor")), h.get("sube", NADIE)
        paciente = h.get("pid") or h.get("episodio") or h.get("cama", "")
        g = grupos.setdefault((paciente, autor, sube), Grupo(
            autor=autor, sube=sube, firma=h.get("firma", ""), pid=h.get("pid", ""), episodio=h.get("episodio", "")))
        g.cama = h.get("cama", "") or g.cama   # si se trasladó en el lote, la cama donde quedó
        g.tipos[h["tipo"]] += 1
        if h.get("id"):
            g.ids.append(h["id"] if h.get("id_del_rce") else id_seguro(h["id"]))
    return list(grupos.values())


def repartir(grupos: list) -> tuple:
    """(los que llevan línea propia, los que van juntos en la última)."""
    return (grupos, []) if len(grupos) <= MAX_LINEAS else (grupos[:MAX_LINEAS - 1], grupos[MAX_LINEAS - 1:])


def resumen_de_varios(grupos: list) -> str:
    """Los que no alcanzaron línea propia. Primero todos los pacientes (siempre caben: un lote trae a lo más 800 registros y
    cada uno es un id de 45 caracteres o menos); después, hasta donde alcance, quién y cuántos de cada uno."""
    todos = "pacientes: " + ",".join(dict.fromkeys(g.pid or g.episodio or "sin vínculo" for g in grupos))
    partes, largo = [], len(todos)
    for g in grupos:
        parte = " ".join(x for x in (f"paciente {g.pid or g.episodio or 'sin vínculo'}", g.cama and f"cama {g.cama}",
                                     f"autor {persona(g.autor, g.sube)[0]}",
                                     f"{sum(g.tipos.values())} registros") if x)
        largo += len(parte) + 3
        if largo > MAX_IDS:
            partes.append("…")
            break
        partes.append(parte)
    return f"otros {len(grupos)} grupos · {todos} · detalle: " + " | ".join(partes)


# ---------------------------------------------------------------------------
# AUDIT_LOG
# ---------------------------------------------------------------------------

def _linea(ahora, accion, texto, g: Grupo) -> None:
    quien, nota = persona(g.autor, g.sube)
    detalle = g.detalle()
    auditoria.auditar(ahora, email=quien, firma=g.firma or "KAPTUS", accion=accion, entidad="PULSE",
                      id_entidad=g.cama, patient_id=g.pid, resumen=texto + CORTE + nota + (f" · {detalle}" if detalle else ""))


def anotar(ahora, accion: str, texto: str, *, autor, firma="", cama="", pid="") -> None:
    """La línea de una acción directa del celular: el texto de Diego más quién y de qué paciente."""
    _linea(ahora, accion, _corto(texto), Grupo(autor=correo(autor), sube=quien_sube(), firma=firma, cama=cama,
                                               pid=pid))


def anotar_grupos(ahora, accion: str, accion_detalle: str, texto: str, hechos: list, *, autor="",
                  sube: "Sube | None" = None, firma="") -> None:
    """La línea de un conjunto. Si todo es de un paciente y un autor, una sola; si no, la del total (con `autor` y `sube`,
    los comunes) y las `accion_detalle`, una por grupo."""
    grupos = agrupar(hechos)
    if len(grupos) == 1:
        _linea(ahora, accion, _corto(texto), grupos[0])
        return
    _linea(ahora, accion, _corto(texto), Grupo(autor=autor, sube=sube or quien_sube(), firma=firma))
    propios, juntos = repartir(grupos)
    for g in propios:
        _linea(ahora, accion_detalle, f"{sum(g.tipos.values())} registros", g)
    if juntos:
        auditoria.auditar(ahora, email=VARIOS, firma="KAPTUS", accion=accion_detalle, entidad="PULSE",
                          resumen=resumen_de_varios(juntos))


def _corto(texto) -> str:
    """El texto de Diego con su tope de 300, sin un RUT que alguien haya escrito en el nombre de un equipo."""
    from .kaptus_lote import _cortar
    return _cortar(sin_rut(texto), 300)
