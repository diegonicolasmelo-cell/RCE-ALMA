"""Lecturas de evoluciones que necesita el arranque: porte de `obtenerEvosDelDia` (v2/svc_evoluciones.gs) y de
`plantillasListar` (v2/svc_plantillas.gs). Commit de Diego 499358a. El resto de la familia (guardar, anular, el texto
clínico) llega con la familia 2d."""
from . import config, fechas, js, repo
from .camas import INTERNO, completa, err, leer_todos, ok, s, stat_iso

# Lo que viaja de cada evolución al Registro Diario (y a la vista retrospectiva de camas).
_CAMPOS = ("PAC_NOMBRE", "PAC_EDAD", "PAC_SEXO", "PAC_DIAGNOSTICO", "VENT_SOPORTE", "DIA_ESTADIA", "DIAS_VM",
           "DIAS_VM_PREVIOS", "DIAS_VNI_PREVIOS", "RESP_KTR_CANT", "KTM_REALIZADA", "KTM_SUSPENDIDA", "KTM_NIVEL_KTR",
           "PROC_RESUMEN", "PLAN_FIRMA_KINE", "EXT_OCURRIO", "DECAN_OCURRIO", "PATIENT_ID", "COD_PACIENTE")


def _del_dia(hoja: str, f: str) -> list:
    """repoLeerFiltrado(hoja, 'TURNO_KEY', k => String(k).indexOf(f) === 0), con las filas completas."""
    filas = [fila for fila, celda in repo.columna(hoja, "TURNO_KEY") if js.texto(celda).startswith(f)]
    leidas = repo.leer_filas(hoja, filas)   # de una vez: una consulta por fila crecía con el turno
    return [completa(hoja, leidas.get(fila)) for fila in filas]


def obtener_evos_del_dia(fecha, ahora) -> dict:
    """obtenerEvosDelDia: las evoluciones del día de las dos hojas (manda la viva si una fila está en las dos), con
    los anexos del día pegados a su evolución."""
    try:
        f = js.texto(js.o(fecha, fechas.hoy(ahora)))[:10]
        vivas = _del_dia("EVOLUCIONES", f)
        archivadas = _del_dia("EVOLUCIONES_ARCHIVO", f)

        def clave(e):
            return "|".join(js.texto(e.get(c)) for c in ("ID_CAMA", "TURNO_KEY", "PATIENT_ID"))

        ya = {clave(e) for e in vivas}
        evos = []
        for e in vivas + [a for a in archivadas if clave(a) not in ya]:
            o = {"ID_CAMA": js.texto(e["ID_CAMA"]), "TURNO_KEY": js.texto(e["TURNO_KEY"])}
            for c in _CAMPOS:
                o[c] = e.get(c, "")
            o["VENT_VIA_AEREA"] = js.o(e.get("VENT_VIA_AEREA_FINAL"), e.get("VENT_VIA_AEREA"), "")
            o["VENT_MODO"] = js.o(e.get("VENT_MODO_FINAL"), e.get("VENT_MODO"), "")
            o["KTM_NIVEL"] = e.get("KTM_NIVEL_KTR", "")
            o["FASE_JSON"] = e.get("FASE_JSON", "")
            evos.append(o)
        try:
            anexos = [p for p in leer_todos("PROCEDIMIENTOS")
                      if stat_iso(p.get("FECHA")) == f and js.texto(p.get("TIPO_PROC")) == "anexo"]
            usado = set()
            for e in evos:
                propios = []
                for i, p in enumerate(anexos):
                    if i in usado or js.texto(p.get("ID_CAMA")) != js.texto(e["ID_CAMA"]):
                        continue
                    if stat_iso(p.get("FECHA")) + "-" + js.texto(p.get("TURNO")) != js.texto(e["TURNO_KEY"]):
                        continue
                    pp, pe = s(p.get("PATIENT_ID")), s(e.get("PATIENT_ID"))
                    if pp and pe and pp != pe:
                        continue
                    usado.add(i)
                    propios.append({"id": js.texto(p.get("ID_PROC")), "nombre": s(p.get("NOMBRE_PROC")),
                                    "ts": s(p.get("TIMESTAMP"))})
                if propios:
                    e["ANEXOS"] = propios
        except Exception:  # noqa: BLE001 — sin anexos legibles el Registro sale igual, sin ×
            pass
        return ok(evos)
    except Exception as e:  # noqa: BLE001
        return err(f"obtenerEvosDelDia: {type(e).__name__}", INTERNO)


def plantillas_listar() -> list:
    """plantillasListar: el catálogo activo de plantillas, ordenado, como lo consume la barra."""
    try:
        activas = [p for p in leer_todos("PLANTILLAS_EVOLUCION") if config.es_verdadero(p.get("ACTIVO"))]
        activas.sort(key=lambda p: js.entero(p.get("ORDEN")) or 0)
        return [{"id": js.texto(p.get("ID")), "dueno": s(p.get("DUENO")), "caso": js.texto(js.o(p.get("CASO"), "general")),
                 "nombre": s(p.get("NOMBRE")), "cuerpo": s(p.get("CUERPO")), "activo": True,
                 "actualizado": s(p.get("ACTUALIZADO")), "por": s(p.get("ACTUALIZADO_POR"))} for p in activas]
    except Exception:  # noqa: BLE001
        return []
