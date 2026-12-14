"""Con la bitácora normal rota y el repuesto sano, el catálogo entero de la pantalla y del celular funciona igual: cada
escenario de paridad se corre dos veces (bitácora sana; rota con repuesto, y después el traspaso) y la base tiene que
terminar igual, línea por línea y en el mismo orden. Todo inventado."""
import re

from django.db import OperationalError

from movil.pruebas import paridad as paridad_movil
from rce import esquema
from rce.api.pruebas import paridad
from rce.api.pruebas.test_bitacora_junto_al_cambio import (bitacora_rota, cuenta, entrar, falla_al_insertar,  # noqa: F401
                                                           se_deshace)
from rce.api.pruebas.test_despachador import AHORA, con_bases
from rce.enrutador import ALIAS
from rce.logica import repo, repuesto
from rce.models import BitacoraRepuesto, RegistroAcceso


def hojas_y_accesos() -> dict:
    salida = {h: repo.leer(h) for h in esquema.hojas()}
    for f in salida["KAPTUS_EVENTOS"]:   # el id de una corrección o anulación termina al azar, como en Diego
        f["ID_EVENTO"] = re.sub(r"^((?:corr|anul)[a-z0-9]{8})[a-z0-9]+$", r"\1", str(f.get("ID_EVENTO", "")))
    salida["accesos"] = list(RegistroAcceso.objects.using(ALIAS).order_by("pk").values("en", "quien", "desde", "accion",
                                                                                       "episodios"))
    return salida


def dos_veces(correr) -> tuple:
    """(con la bitácora sana, con la rota y traspasada, cuántas líneas pasaron por el repuesto)"""
    with se_deshace():
        oks = correr()
        sana = {**hojas_y_accesos(), "oks": oks}
    with se_deshace():
        with (bitacora_rota(con_repuesto=True),
              falla_al_insertar(RegistroAcceso._meta.db_table, 10_000, OperationalError("tabla rota"))):
            oks = correr()
        pasaron = BitacoraRepuesto.objects.using(ALIAS).count()
        repuesto.traspasar(AHORA)
        assert not repuesto.hay_lineas()
        return sana, {**hojas_y_accesos(), "oks": oks}, pasaron


@con_bases
def test_la_pantalla_termina_igual(client):
    malos, pasaron = [], 0
    for familia in paridad.familias():
        for nombre in paridad.nombres(familia):
            esc, _ = paridad.cargar(familia, nombre)

            def correr():
                crudas = []
                with paridad.corrida(esc) as ctx:
                    sin_romper(lambda: paridad.sembrar(ctx))
                    for paso in esc.get("pasos", []):
                        r = paridad.ejecutar_paso(paso, ctx, client, crudas)
                        token = r.pop("_token", None)
                        crudas.append({**r, "data": {**r["data"], "token": token}} if token else r)
                return [r.get("ok") for r in crudas]

            sana, rota, n = dos_veces(correr)
            pasaron += n
            malos += [(familia, nombre, k) for k in sana if sana[k] != rota[k]]
    assert not malos, malos
    assert pasaron > 300


@con_bases
def test_el_celular_termina_igual(client, settings):
    malos, pasaron = [], 0
    for nombre in paridad_movil.nombres():
        esc, grab = paridad_movil.cargar(nombre)

        def correr():
            with paridad_movil.corrida(esc, settings) as ctx:
                sin_romper(lambda: paridad_movil.sembrar(ctx))
                oks = []
                for i, paso in enumerate(esc.get("pasos", [])):
                    ctx.acepto_registro = grab["pasos"][i].get("respuesta", {}).get("ok") is True
                    oks.append(paridad_movil.ejecutar_paso(paso, ctx, client).get("ok"))
                return oks

        sana, rota, n = dos_veces(correr)
        pasaron += n
        malos += [(nombre, k) for k in sana if sana[k] != rota[k]]
    assert not malos, malos
    assert pasaron > 50


def sin_romper(sembrar) -> None:
    """La siembra escribe líneas de antes de la falla: van a su bitácora aunque después esté rota."""
    rota, repo.insertar = repo.insertar, _INSERTAR
    try:
        sembrar()
    finally:
        repo.insertar = rota


_INSERTAR = repo.insertar
