"""Lado Django de la comparación de cifras: sobre el alias `rce` YA cargado con la exportación, mes a mes,
`rem.generar_rem` (sin guardar), `estadisticas.calcular_indicadores` y `estadisticas.obtener_stats`, y el mismo rango
entero para indicadores y estadísticas. Devuelve el documento de `salida` (solo números).

Las funciones de lógica se llaman directo (sin sesión ni coordinación, que no cambian cifras), igual que el lado
Google llama a `generarREM`, `calcularIndicadores` y `obtenerStats` sin pasar por `api()`. El reloj de cada mes es
el día 1 del mes siguiente a las 12:00 (America/Santiago) en los dos lados.

La fila mensual de ESTADISTICAS_REM (DIAS_CAMA, TURNOS_VM…) no vuelve en la respuesta del REM: se lee generando el
REM con `guardar=True` dentro de una transacción que se deshace (en la base temporal o la de pruebas: nada queda)."""
import calendar
import json
from datetime import datetime
from zoneinfo import ZoneInfo

from django.db import transaction

from ..enrutador import ALIAS
from ..logica import estadisticas, rem, repo
from . import salida

ZONA = ZoneInfo("America/Santiago")
CORREO = "cifras@inventado.test"
COLUMNAS_FILA_REM = ("INGRESOS", "DIAS_CAMA", "TURNOS_VM", "TURNOS_KTM", "TURNOS_KTMC", "SUM_KTR", "KTR_PROM", "DIAG_JSON")


def meses(desde: str, hasta: str) -> list:
    a, m = (int(x) for x in desde.split("-"))
    fin = tuple(int(x) for x in hasta.split("-"))
    if (a, m) > fin:
        raise ValueError("--desde es posterior a --hasta")
    out = []
    while (a, m) <= fin:
        out.append(f"{a:04d}-{m:02d}")
        a, m = (a + 1, 1) if m == 12 else (a, m + 1)
    return out


def ultimo_dia(mes: str) -> str:
    a, m = (int(x) for x in mes.split("-"))
    return f"{mes}-{calendar.monthrange(a, m)[1]:02d}"


def reloj_despues(mes: str) -> datetime:
    a, m = (int(x) for x in mes.split("-"))
    a, m = (a + 1, 1) if m == 12 else (a, m + 1)
    return datetime(a, m, 1, 12, 0, tzinfo=ZONA)


def fijar_fuente(fuente: str) -> None:
    """CONFIG.FUENTE_REM = fuente (la primera fila con esa clave, como lee `config.valor`)."""
    fila = repo.buscar_fila("CONFIG", "CLAVE", "FUENTE_REM")
    if fila is None:
        repo.insertar("CONFIG", {"CLAVE": "FUENTE_REM", "VALOR": fuente})
    else:
        repo.escribir_fila("CONFIG", fila, {"CLAVE": "FUENTE_REM", "VALOR": fuente})


def _datos(r: dict, que: str) -> dict:
    if not isinstance(r, dict) or r.get("ok") is not True:
        codigo = r.get("codigo") if isinstance(r, dict) else "?"
        raise RuntimeError(f"{que} no respondió ok ({codigo})")
    return r["data"]


def _fila_rem(anio: str, mm: str, ahora) -> dict:
    with transaction.atomic(using=ALIAS):
        _datos(rem.generar_rem(anio, mm, email=CORREO, ahora=ahora, entregados=[], guardar=True), "GENERAR_REM")
        fila = repo.buscar("ESTADISTICAS_REM", "MES", f"{anio}-{mm}") or {}
        transaction.set_rollback(True, using=ALIAS)
    out = {c: fila.get(c) for c in COLUMNAS_FILA_REM}
    try:
        out["DIAG_JSON"] = json.loads(out["DIAG_JSON"]) if isinstance(out["DIAG_JSON"], str) else out["DIAG_JSON"]
    except ValueError:
        out["DIAG_JSON"] = None
    return out


def calcular(desde: str, hasta: str, fuente: "str | None" = None) -> dict:
    """{mes: {bloque: …}} ya saneado (solo números)."""
    r = salida.reglas()
    sal_ = salida.sal()
    if fuente:
        fijar_fuente(fuente)
    lista = meses(desde, hasta)
    out = {}
    for mes in lista:
        anio, mm = mes.split("-")
        ahora = reloj_despues(mes)
        d = _datos(rem.generar_rem(anio, mm, email=CORREO, ahora=ahora, entregados=[], guardar=False), "GENERAR_REM")
        celdas = rem.celdas_rem28(d["rem28"])
        out[mes] = {
            "rem28": {f"{f},{c}": salida.sanear(v, r, sal_) for (f, c), v in sorted(celdas.items())},
            "rem": salida.sanear({k: v for k, v in d.items() if k != "rem28"}, r, sal_),
            "estadisticasRem": salida.sanear(_fila_rem(anio, mm, ahora), r, sal_),
            "indicadores": salida.sanear(_datos(estadisticas.calcular_indicadores(f"{mes}-01", ultimo_dia(mes), []),
                                                "GET_INDICADORES"), r, sal_),
            "stats": salida.sanear(_datos(estadisticas.obtener_stats(f"{mes}-01", ultimo_dia(mes)), "GET_STATS"), r, sal_),
        }
    rango = f"{lista[0]}..{lista[-1]}"
    out[rango] = {
        "indicadores": salida.sanear(_datos(estadisticas.calcular_indicadores(f"{lista[0]}-01", ultimo_dia(lista[-1]),
                                                                              []), "GET_INDICADORES"), r, sal_),
        "stats": salida.sanear(_datos(estadisticas.obtener_stats(f"{lista[0]}-01", ultimo_dia(lista[-1])), "GET_STATS"),
                               r, sal_),
    }
    salida.afirmar_solo_cifras(out, r)
    return out


def meta(desde: str, hasta: str, fuente: "str | None") -> dict:
    return {"lado": "django", "desde": desde, "hasta": hasta, "fuente": fuente or "la de la exportación",
            "sal": "propia" if salida.sal() != salida.SAL_FIJA else "fija", "selloSal": salida.sello_sal()}
