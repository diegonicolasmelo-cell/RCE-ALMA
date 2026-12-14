"""Plantillas de evolución: porte de `plantillaGuardar`, `plantillaDesactivar` y `_plantComodinesMalos`
(v2/svc_plantillas.gs, commit de Diego 499358a). `plantillasListar` ya está en `evoluciones.py` (lo usa GET_BOOT).

Como Diego: una plantilla es de una persona (su firma, que manda el cliente en `dueno`) o de la UNIDAD (exige la
sesión de coordinación, `datos.token`); nada se borra (se retira con ACTIVO=false); los comodines salen solo del
catálogo. Las dos escrituras corren bajo el candado de escritura del RCE (`conLock` de Diego).

Diferencia deliberada (revisión de seguridad del PR #51): Diego confía en el `dueno` que manda el cliente («sin login
no hay cómo probar que quien manda MCC es MCC»). Aquí hay sesión: una plantilla personal solo se guarda o retira si
`dueno` es la firma de la sesión (`ctx`), y ACTUALIZADO_POR sale de la sesión (la de coordinación para las de la
UNIDAD). Los rechazos de Diego van antes, con su mismo mensaje; este es el último. La pantalla manda como dueño
`_plantFirma()` (la firma del formulario, que `autorizar` ya exige que sea la de la sesión) o UNIDAD."""
import re

from rce.enrutador import ALIAS
from rce.models import modelo
from tens.formato import largo_utf16

from . import coordinacion, fechas, ids, js, repo
from .camas import buscar_completa, con_candado, err, ok

HOJA = "PLANTILLAS_EVOLUCION"
NO_AUTORIZADO, VALIDACION, NO_ENCONTRADO = "NO_AUTORIZADO", "VALIDACION", "NO_ENCONTRADO"

CASOS = ("general", "ingreso", "vm_nc", "destete_dif", "pve_frustra", "pve_sup_sin_ext", "ext", "post_ext", "reintub",
         "intub", "autoext", "tqt", "destete_tqt", "decan", "prono", "rehab", "sin_nov")
# 🔴 La misma lista que PLANT_COMODINES_SRV de Diego (y que PLANT_COMODINES del cliente).
COMODINES = frozenset((
    "encabezado", "dia", "fase", "via_aerea", "soporte", "parametros",
    "pve", "pve_n", "weaning_grado", "secreciones", "sedacion", "hemodinamia", "neurologico",
    "reintubacion", "extubacion", "tqt", "decanulacion", "ktm", "evaluaciones", "posicion",
    "gases", "anotaciones", "plan", "nota", "relato",
    "intubacion", "desvinculacion", "aislamiento", "auscultacion", "cultivos", "inhalo", "vfon",
    "imt", "ems", "educacion",
    "aet", "reingreso", "upot",
    "dia_estadia", "diagnostico", "edad",
    "via_aerea_tipo", "tot_numero", "tot_cm", "tqt_numero", "dias_vm", "dias_va", "soporte_tipo",
    "modo", "vt", "fr", "ti", "pmax", "pmedia", "peep", "ppl", "autopeep", "ps", "fio2", "spo2",
    "pafi", "sedacion_escalon", "sas", "sas_meta", "gcs", "cooperacion", "hdn", "dva",
    "secr_tipo", "secr_cantidad",
    "gcs_o", "gcs_v", "gcs_m", "s5q", "camicu", "mp", "ruidos",
    "ph", "paco2", "pao2", "hco3", "eb", "lactato", "sato2", "mrc", "fss", "pimax",
    "dias_tot", "dias_tqt", "dva_n", "ipap", "epap", "flujo", "litros", "uma"))
NOMBRE_MAX, CUERPO_MAX, DUENO_MAX = 40, 4000, 15

_COMODIN = re.compile(r"\{([^{}]*)\}")
_ALGUN_COMODIN = re.compile(r"\{[a-z0-9_]+\}", re.IGNORECASE | re.ASCII)


def _s(x) -> str:
    """String(x || '')."""
    return js.texto(js.o(x, ""))


def comodines_malos(cuerpo: str) -> str:
    """_plantComodinesMalos: los comodines que no están en el catálogo, separados por coma ('' si todos existen)."""
    return ", ".join("{" + k + "}" for k in _COMODIN.findall(cuerpo) if js.recortar(k).lower() not in COMODINES)


def _firma_de_sesion(ctx) -> str:
    """La firma del kinesiólogo de la sesión, como se comparan los dueños (sin espacios, en mayúsculas)."""
    return js.recortar(_s((ctx or {}).get("firma"))).upper()


def _cuantas() -> int:
    """repoLeerTodos('PLANTILLAS_EVOLUCION').length, contado por la base."""
    return modelo(HOJA).objects.using(ALIAS).count()


def guardar(datos: dict, ahora, ctx: "dict | None" = None) -> dict:
    """plantillaGuardar: crea o edita. datos: {id?, dueno, caso, nombre, cuerpo, token?}."""
    def hacer():
        dueno = js.recortar(_s(datos.get("dueno"))).upper()
        caso = js.recortar(js.texto(js.o(datos.get("caso"), "general")))
        nombre = js.recortar(_s(datos.get("nombre")))
        cuerpo = _s(datos.get("cuerpo")).replace("\r", "")
        if not dueno or largo_utf16(dueno) > DUENO_MAX:
            return err("Falta la firma dueña de la plantilla.", VALIDACION)
        if not nombre:
            return err("Ponle un nombre a la plantilla.", VALIDACION)
        if largo_utf16(nombre) > NOMBRE_MAX:
            return err(f"El nombre es muy largo (máx. {NOMBRE_MAX}).", VALIDACION)
        if not js.recortar(cuerpo):
            return err("La plantilla está vacía.", VALIDACION)
        if largo_utf16(cuerpo) > CUERPO_MAX:
            return err(f"La plantilla es muy larga (máx. {CUERPO_MAX} caracteres).", VALIDACION)
        if caso not in CASOS:
            return err("Caso desconocido: " + caso, VALIDACION)
        malos = comodines_malos(cuerpo)
        if malos:
            return err("Comodín desconocido: " + malos + ". Los comodines se eligen del menú, no se escriben.",
                       VALIDACION)
        if not _ALGUN_COMODIN.search(cuerpo):
            return err("La plantilla no trae ningún comodín: sería el mismo texto para todos los pacientes.",
                       VALIDACION)
        firma = ""
        if dueno == "UNIDAD":
            g = coordinacion.exigir_sesion(datos.get("token"), ahora, (ctx or {}).get("email"))
            if not g.get("ok"):
                return g
            firma = g["firma"]
        id_ = js.recortar(_s(datos.get("id")))
        previa = None
        if id_:
            previa = buscar_completa(HOJA, "ID", id_)
            if previa is None:
                return err("Esa plantilla ya no existe.", NO_ENCONTRADO)
            if js.texto(previa["DUENO"]) != dueno:
                return err("No puedes editar la plantilla de otra persona: cópiala como tuya.", NO_AUTORIZADO)
        mia = _firma_de_sesion(ctx)
        if dueno != "UNIDAD" and dueno != mia:
            return err(f"No puedes guardar una plantilla a nombre de {dueno}: tu firma es {mia or '(ninguna)'}.",
                       NO_AUTORIZADO)
        fila = {"ID": id_ or ids.nuevo_uid("pl", ahora), "DUENO": dueno, "CASO": caso, "NOMBRE": nombre,
                "CUERPO": cuerpo, "ACTIVO": True,
                "ORDEN": previa["ORDEN"] if previa is not None else _cuantas() + 1,
                "ACTUALIZADO": fechas.ahora_ts(ahora), "ACTUALIZADO_POR": firma or mia}
        repo.upsert(HOJA, "ID", fila)
        return ok({"id": fila["ID"], "plantilla": {
            "id": fila["ID"], "dueno": dueno, "caso": caso, "nombre": nombre, "cuerpo": cuerpo, "activo": True,
            "actualizado": fila["ACTUALIZADO"], "por": fila["ACTUALIZADO_POR"]},
            "accion": "plantilla_editada" if previa is not None else "plantilla_creada", "entidad": HOJA})
    return con_candado("plantillaGuardar", hacer)


def desactivar(datos: dict, ahora, ctx: "dict | None" = None) -> dict:
    """plantillaDesactivar: retira (ACTIVO=false; nada se borra) la propia, o la de la unidad con la sesión de
    coordinación."""
    def hacer():
        id_ = js.recortar(_s(datos.get("id")))
        p = buscar_completa(HOJA, "ID", id_) if id_ else None
        if p is None:
            return err("Esa plantilla no existe.", NO_ENCONTRADO)
        dueno = js.recortar(_s(datos.get("dueno"))).upper()
        mia = _firma_de_sesion(ctx)
        if js.texto(p["DUENO"]) == "UNIDAD":
            g = coordinacion.exigir_sesion(datos.get("token"), ahora, (ctx or {}).get("email"))
            if not g.get("ok"):
                return g
            por = js.o(g.get("firma"), "coordinacion")
        elif js.texto(p["DUENO"]) != dueno:
            return err("Solo el dueño de la plantilla puede retirarla.", NO_AUTORIZADO)
        elif dueno != mia:
            return err(f"No puedes retirar una plantilla a nombre de {dueno}: tu firma es {mia or '(ninguna)'}.",
                       NO_AUTORIZADO)
        else:
            por = mia
        if not repo.actualizar(HOJA, "ID", id_, {"ACTIVO": False, "ACTUALIZADO": fechas.ahora_ts(ahora),
                                                 "ACTUALIZADO_POR": por}):
            raise RuntimeError("plantilla sin fila")
        return ok({"id": id_, "accion": "plantilla_retirada", "entidad": HOJA})
    return con_candado("plantillaDesactivar", hacer)
