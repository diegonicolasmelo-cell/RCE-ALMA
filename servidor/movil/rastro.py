"""La línea de MOVIL_AUDITORIA de lo que cambia en las hojas MOVIL_*: quién y de qué paciente (decisión de Manuel,
13-dic-2026; Diego no deja ninguna). Una por paciente y autor en cada lote, solo de lo que entró: un reenvío que no agrega
nada no deja línea. Quién se escribe y cómo se reparte: `rce.logica.autoria`."""
from datetime import datetime

from django.db.models import Q

from rce import esquema
from rce.logica import autoria, js, repo

from . import auditoria

GUARDADOS = "registros_guardados"
CORRECCIONES = "correcciones_rce"      # lo que baja `leer` de lo corregido en el PC
RUTINA = (GUARDADOS, CORRECCIONES)     # la pantalla de administración no deja que desplacen a las demás
_TIPO = {"episodios": "episodio", "controles": "control", "eventos": "evento", "apk": "APK"}


def _pacientes(episodios: set) -> dict:
    """{episodio: (cama, pid)} según la última versión guardada de cada estadía; el pid también sale de un `rce-<pid>`."""
    salida = {e: ("", autoria.pid_seguro(e[4:]) if e.startswith("rce-") else "") for e in episodios}
    atributo = esquema.hoja("MOVIL_EPISODIOS").columna("episodioId").atributo
    for _, f in repo.leer_columnas("MOVIL_EPISODIOS", ("episodioId", "json"),
                                   filtro=Q(**{atributo + "__in": sorted(episodios)})):
        try:
            d = js.parse(js.texto(f["json"]))
        except ValueError:
            continue
        ep = js.texto(f["episodioId"])
        if isinstance(d, dict) and ep in salida:
            n = js.entero(js.texto(js.o(d.get("cama"), "")).rpartition("-")[2])
            salida[ep] = ("" if n is None else str(n), autoria.pid_seguro(d.get("pidRce")) or salida[ep][1])
    return salida


def _autor(llave: str, r: dict):
    """Quién firma el registro. El titular de un episodio es de quién es la cama, no su autor."""
    return js.o(r.get("rutAutor"), r.get("autor"), "" if llave == "episodios" else js.o(r.get("rutTitular"), ""))


def anotar(ahora: datetime, accion: str, guardados: dict, quien=None) -> None:
    """`guardados`: {llave de la hoja: [registros que entraron]}. `quien(autor)`, si se da, escribe la persona (las
    correcciones del RCE las firma alguien del PC); si no, sale de `autoria.persona`."""
    registros = [(k, r) for k, lista in guardados.items() for r in lista]
    if not registros:
        return
    de = _pacientes({js.texto(js.o(r.get("episodioId"), "")) for _, r in registros} - {""})
    hechos = []
    for llave, r in registros:
        ep = js.texto(js.o(r.get("episodioId"), ""))
        cama, pid = de.get(ep, ("", ""))
        hechos.append({"autor": _autor(llave, r), "sube": autoria.quien_sube(), "episodio": autoria.id_seguro(ep),
                       "cama": cama, "pid": pid, "tipo": _TIPO[llave], "id": r["id"],
                       "firma": quien(_autor(llave, r)) if quien else ""})
    propios, juntos = autoria.repartir(autoria.agrupar(hechos))
    for g in propios:
        usuario, nota = (g.firma, g.firma) if quien else autoria.persona(g.autor, g.sube)
        paciente = " · ".join(x for x in (g.cama and f"cama {g.cama}", g.pid and f"paciente {g.pid}",
                                          g.episodio and f"episodio {g.episodio}") if x) or "sin paciente"
        auditoria.registrar(ahora, usuario, accion, f"{paciente}{autoria.CORTE}{nota} · {g.detalle()}", obligatoria=True)
    if juntos:
        auditoria.registrar(ahora, autoria.VARIOS, accion, autoria.resumen_de_varios(juntos),
                            obligatoria=True)
