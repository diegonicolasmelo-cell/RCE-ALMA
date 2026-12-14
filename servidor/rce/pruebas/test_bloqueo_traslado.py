"""Después del corte el traslado no puede correr encima de lo que el equipo registró en Django; antes, el ensayo, el
traslado real y sus repeticiones siguen funcionando. Todo inventado."""
import threading
from io import StringIO

import pytest
from django.core.cache import cache
from django.core.management import CommandError, call_command
from django.db import InterfaceError, OperationalError, ProgrammingError, connections, transaction
from django.db.backends.base.base import BaseDatabaseWrapper

from movil.pruebas import paridad as paridad_movil
from rce import esquema, models
from rce.api import despachador, solo_lectura
from rce.api.pruebas import paridad
from rce.api.pruebas.test_bitacora_junto_al_cambio import (cuenta, distintas, entrar, foto, se_deshace)  # noqa: F401
from rce.api.pruebas.test_despachador import AHORA, con_bases
from rce.enrutador import ALIAS
from rce.logica import auditoria, config, notificaciones, repo, repuesto
from rce.pruebas.conftest import con_base
from rce.pruebas.test_indivisible_mariadb import en_hilos
from rce.traslado import bloqueo, carga
from rce.traslado.lector import Exportacion

solo_mariadb = pytest.mark.skipif(connections[ALIAS].vendor != "mysql", reason="solo con KAPTUS_PRUEBAS_DB=mysql://…")


def trasladar(carpeta) -> str:
    salida = StringIO()
    call_command("rce_trasladar", str(carpeta), stdout=salida)
    return salida.getvalue()


def se_niega(carpeta, que: str) -> None:
    """Se niega con ese motivo, sin cambiar nada, por el comando y por dentro."""
    antes = foto()
    with pytest.raises(CommandError, match=que):
        trasladar(carpeta)
    with pytest.raises(carga.ErrorDeTraslado, match=que):
        carga.trasladar(Exportacion(carpeta), ALIAS)
    assert not distintas(antes, foto())


def marcar(*args) -> str:
    salida = StringIO()
    call_command("rce_equipo_en_django", *args, stdout=salida)
    return salida.getvalue()


# --- Lo que tiene que seguir funcionando ------------------------------------------------------------------------------------

@con_base
def test_traslado_repetido_y_con_otra_exportacion_antes_de_abrir(carpeta_inventada, copia):
    trasladar(carpeta_inventada)
    trasladar(carpeta_inventada)
    copia.poner("TIMELINE", 2, "TIPO", "cambiado")
    copia.guardar("KAPTUS_EVENTOS", copia.valores("KAPTUS_EVENTOS")[:-1])
    assert "cambiadas 1" in trasladar(copia.carpeta)
    trasladar(carpeta_inventada)
    assert bloqueo.motivo(ALIAS) is None


@con_base
def test_un_traslado_que_fallo_a_medias_se_puede_repetir(carpeta_inventada, monkeypatch):
    with monkeypatch.context() as m:
        m.setattr(carga, "_marcar_huerfanas", lambda alias: (_ for _ in ()).throw(RuntimeError("corte")))
        with pytest.raises(RuntimeError):
            trasladar(carpeta_inventada)
    trasladar(carpeta_inventada)


@con_base
def test_entrar_y_mirar_antes_de_abrir_no_impide_repetirlo(carpeta_inventada):
    trasladar(carpeta_inventada)
    auditoria.auditar(AHORA, accion="LOGIN")
    notificaciones.notif_version_vista("9.99-inventada", AHORA)   # GET_BOOT la agrega solo
    models.RegistroAcceso.objects.using(ALIAS).create(en=AHORA, quien="inventado", accion="X")
    trasladar(carpeta_inventada)


@con_base
def test_el_ensayo_funciona_aunque_la_base_real_ya_este_marcada(carpeta_inventada, settings, monkeypatch, django_db_blocker):
    # La base de ensayo se registra después de empezar la prueba: como en test_ensayo.py.
    monkeypatch.setattr(BaseDatabaseWrapper, "ensure_connection", django_db_blocker._real_ensure_connection)
    settings.RCE_BASE_ENSAYO_URL = ""
    trasladar(carpeta_inventada)
    marcar("--marcar")
    settings.RCE_ESPEJO = True
    salida = StringIO()
    call_command("rce_ensayo_traslado", str(carpeta_inventada), stdout=salida)
    assert "RESULTADO DEL ENSAYO: LIMPIO" in salida.getvalue()


# --- La marca -----------------------------------------------------------------------------------------------------------------

@con_base
def test_con_la_marca_se_niega_siempre(carpeta_inventada):
    with pytest.raises(CommandError, match="ningún traslado"):
        marcar("--marcar")   # una base vacía: no es la del corte
    trasladar(carpeta_inventada)
    with pytest.raises(CommandError, match="NO está puesta"):
        marcar()
    trasladar(carpeta_inventada)
    assert "PUESTA desde" in marcar("--marcar")
    desde = models.EquipoEnDjango.objects.using(ALIAS).get().desde
    assert "SE NIEGA" in marcar("--marcar") and "PUESTA desde" in marcar()
    assert models.EquipoEnDjango.objects.using(ALIAS).get().desde == desde
    se_niega(carpeta_inventada, "ya trabaja en Django")


# --- Sin marca: las señales -------------------------------------------------------------------------------------------------------

def _corrige():
    fila, celdas = repo.leer_con_fila("TIMELINE")[0]
    repo.escribir_fila("TIMELINE", fila, {**celdas, "TIPO": "otro"})


def _agrega():
    repo.insertar("TIMELINE", {"ID_HITO": "h-inventado"})


def _borra():
    repo.borrar_filas("TIMELINE", [repo.leer_con_fila("TIMELINE")[-1][0]])


@con_base
@pytest.mark.parametrize("escribe, que", [
    (_corrige, "TIMELINE"), (_agrega, "TIMELINE"), (_borra, "TIMELINE"),
    (lambda: notificaciones.notif_registrar({"tipo": "aviso", "titulo": "Inventado"}, AHORA), "NOTIFICACIONES"),
    (lambda: config.fijar_propiedad("ASIG_TURNO_2026-12-10-Dia", "{}"), "propiedades"),
    (lambda: models.PendienteRce.objects.using(ALIAS).create(id_item="i", creado="x", json="{}"), "celular"),
    (lambda: models.EgresoAplicado.objects.using(ALIAS).create(id_item="i", hora_toma="x", patient_id="p", en=AHORA), "egresos"),
    (lambda: repuesto.guardar("AUDIT_LOG", {"ID": "x"}, AHORA), "repuesto")])
def test_sin_marca_se_niega_si_django_escribio(carpeta_inventada, escribe, que):
    trasladar(carpeta_inventada)
    escribe()
    se_niega(carpeta_inventada, que)


@con_base
def test_sin_ningun_traslado_previo_solo_acepta_hojas_vacias(carpeta_inventada):
    repo.insertar("AUDIT_LOG", {"ID": "entrada"})   # alguien entró a mirar la base vacía
    trasladar(carpeta_inventada)
    models.CorridaTraslado.objects.using(ALIAS).update(resumen={"hojas": {}})   # una corrida de antes del rastro
    se_niega(carpeta_inventada, "EVOLUCIONES")


def contenido() -> dict:
    """Lo que dice la base clínica, sin la bitácora ni el aviso automático de versión, y sin lo que cambia solo al
    reescribir lo mismo (el cifrado y la hora de una propiedad)."""
    salida = {h: repo.leer_con_fila(h) for h in esquema.hojas() if h not in bloqueo.BITACORAS}
    salida["NOTIFICACIONES"] = [x for x in salida["NOTIFICACIONES"] if x[1].get("TIPO") != "version"]
    salida["propiedades"] = dict(models.PropiedadScript.objects.using(ALIAS).values_list("clave", "valor"))
    return salida


@con_bases
def test_todo_el_catalogo_un_cambio_se_detecta_y_una_lectura_no(client, settings):
    """Cada paso de los escenarios de la pantalla y del celular: el rastro cambia si y solo si cambió lo que dice la base,
    y ninguna lectura lo cambia ni deja filas en las tablas propias de Django."""
    malos, vistos = [], {"cambio": 0, "lectura": 0}

    def propias():
        return [m.objects.using(ALIAS).exists() for m in bloqueo.SOLO_DE_DJANGO]

    def paso_a_paso(donde, pasos, ejecutar, es_lectura):
        for i, paso in enumerate(pasos):
            antes, rastro, tablas = contenido(), bloqueo._rastro_actual(ALIAS), propias()
            ejecutar(i, paso)
            cambio, se_ve, lectura = contenido() != antes, bloqueo._rastro_actual(ALIAS) != rastro, es_lectura(paso)
            vistos["cambio"] += cambio
            vistos["lectura"] += lectura
            if cambio != se_ve or (lectura and (se_ve or propias() != tablas)):
                malos.append((donde, i, paso.get("api") or (paso.get("post") or {}).get("accion"), cambio, se_ve))

    for familia in paridad.familias():
        for nombre in paridad.nombres(familia):
            esc, _ = paridad.cargar(familia, nombre)
            with se_deshace(), paridad.corrida(esc) as ctx:
                paridad.sembrar(ctx)
                crudas = []

                def ejecutar(i, paso):
                    r = paridad.ejecutar_paso(paso, ctx, client, crudas)
                    token = r.pop("_token", None)
                    crudas.append({**r, "data": {**r["data"], "token": token}} if token else r)

                paso_a_paso((familia, nombre), esc.get("pasos", []), ejecutar,
                            lambda p: "api" in p and despachador.modo_de(p["api"]) == "lectura")
    for nombre in paridad_movil.nombres():
        esc, grab = paridad_movil.cargar(nombre)
        with se_deshace(), paridad_movil.corrida(esc, settings) as ctx:
            paridad_movil.sembrar(ctx)

            def ejecutar_movil(i, paso):
                ctx.acepto_registro = grab["pasos"][i].get("respuesta", {}).get("ok") is True
                paridad_movil.ejecutar_paso(paso, ctx, client)

            paso_a_paso(nombre, esc.get("pasos", []), ejecutar_movil,
                        lambda p: isinstance(p.get("post"), dict) and p["post"].get("accion") in solo_lectura.MOVIL_LECTURAS)
    assert not malos, malos
    assert vistos["cambio"] > 150 and vistos["lectura"] > 150, vistos


@con_bases
def test_en_solo_lectura_ninguna_lectura_cambia_el_rastro(client, settings, monkeypatch):
    """La ventana del corte: entre el traslado y la apertura se mira, y eso no puede impedir repetir el traslado. También
    GENERAR_REM y bajar al celular las correcciones del RCE, que fuera de esa ventana sí escriben."""
    malos, vistos, cerrado = [], set(), [False]
    monkeypatch.setattr(solo_lectura, "activo", lambda: cerrado[0])

    def revisar(accion, ejecutar):
        rastro = bloqueo._rastro_actual(ALIAS)
        cerrado[0] = True
        cache.clear()   # la marca de «ya pregunté hace un minuto» no puede tapar la bajada de correcciones
        try:
            ejecutar()
        finally:
            cerrado[0] = False
        vistos.add(accion)
        if bloqueo._rastro_actual(ALIAS) != rastro:
            malos.append(accion)

    for familia in paridad.familias():
        for nombre in paridad.nombres(familia):
            esc, _ = paridad.cargar(familia, nombre)
            with se_deshace(), paridad.corrida(esc) as ctx:
                paridad.sembrar(ctx)
                crudas = []
                for paso in esc.get("pasos", []):
                    def ejecutar(paso=paso):
                        r = paridad.ejecutar_paso(paso, ctx, client, crudas)
                        token = r.pop("_token", None)
                        crudas.append({**r, "data": {**r["data"], "token": token}} if token else r)
                    if paso.get("api") in solo_lectura.LECTURAS:
                        revisar(paso["api"], ejecutar)
                    else:
                        ejecutar()
    for nombre in paridad_movil.nombres():
        esc, grab = paridad_movil.cargar(nombre)
        with se_deshace(), paridad_movil.corrida(esc, settings) as ctx:
            paridad_movil.sembrar(ctx)
            for i, paso in enumerate(esc.get("pasos", [])):
                ctx.acepto_registro = grab["pasos"][i].get("respuesta", {}).get("ok") is True
                accion = (paso.get("post") or {}).get("accion") if isinstance(paso.get("post"), dict) else None
                if accion in solo_lectura.MOVIL_LECTURAS or "get" in paso:
                    revisar(accion or "GET", lambda paso=paso: paridad_movil.ejecutar_paso(paso, ctx, client))
                else:
                    paridad_movil.ejecutar_paso(paso, ctx, client)
    assert not malos, malos
    assert {"GENERAR_REM", "GET_BOOT", "GET"} <= vistos, vistos


# --- El caso excepcional (GUION): vaciar la base entera, con respaldo y OK ----------------------------------------------------------

@pytest.mark.django_db(transaction=True, databases=["default", ALIAS])
def test_vaciar_la_base_entera_permite_empezar_de_nuevo(carpeta_inventada, django_user_model):
    django_user_model.objects.create_user(username="inventada")
    trasladar(carpeta_inventada)
    marcar("--marcar")
    _agrega()
    call_command("flush", database=ALIAS, interactive=False, verbosity=0)
    assert bloqueo.motivo(ALIAS) is None and repo.leer("TIMELINE") == []
    assert django_user_model.objects.count() == 1   # la otra base no se toca
    trasladar(carpeta_inventada)


@con_base
def test_una_exportacion_con_el_aviso_automatico_se_puede_repetir(copia):
    """El aviso «se publicó la versión…» tampoco cuenta si viene en la planilla: las dos huellas se calculan igual."""
    copia.poner("NOTIFICACIONES", 2, "TIPO", "version")
    trasladar(copia.carpeta)
    assert bloqueo.motivo(ALIAS) is None
    trasladar(copia.carpeta)


@con_base
def test_dos_filas_que_cambian_de_lugar_se_ven(carpeta_inventada):
    trasladar(carpeta_inventada)
    (f1, c1), (f2, c2) = repo.leer_con_fila("TIMELINE")[:2]
    assert c1 != c2
    repo.escribir_fila("TIMELINE", f1, c2)
    repo.escribir_fila("TIMELINE", f2, c1)
    se_niega(carpeta_inventada, "TIMELINE")


@con_base
def test_el_motivo_dice_todas_las_causas(carpeta_inventada, settings):
    """Con la marca puesta, quien decide tiene que ver también qué hojas cambiaron y qué quedó en las colas."""
    trasladar(carpeta_inventada)
    marcar("--marcar")
    _agrega()
    repuesto.guardar("AUDIT_LOG", {"ID": "x"}, AHORA)
    settings.RCE_ESPEJO = True
    motivo = bloqueo.motivo(ALIAS)
    for parte in ("ya trabaja en Django", "espejo", "la bitácora de repuesto", "TIMELINE"):
        assert parte in motivo
    assert all(f"- {m}" in marcar() for m in bloqueo.motivos(ALIAS)) and len(bloqueo.motivos(ALIAS)) == 4


@con_base
def test_marcar_dice_en_que_base_y_toma_el_candado(carpeta_inventada, monkeypatch):
    from rce.logica import candado
    trasladar(carpeta_inventada)
    tomados, real = [], candado.tomar
    monkeypatch.setattr(candado, "tomar", lambda n, s: tomados.append(n) or real(n, s))
    assert f"Base: {connections[ALIAS].settings_dict['NAME']}" in marcar("--marcar") and tomados == ["movil"]


@con_base
@pytest.mark.parametrize("codigo, que", [(1205, "no se trasladó nada"), (1213, "no se trasladó nada")])
def test_si_la_base_esta_ocupada_lo_dice_sin_traza(carpeta_inventada, monkeypatch, codigo, que):
    from rce.logica import candado
    with monkeypatch.context() as m:
        m.setattr(candado, "_tomar", lambda *a: (_ for _ in ()).throw(OperationalError(codigo, "x")))
        with pytest.raises(carga.ErrorDeTraslado, match=que):
            carga.trasladar(Exportacion(carpeta_inventada), ALIAS)
    monkeypatch.setattr(carga, "_marcar_huerfanas", lambda a: (_ for _ in ()).throw(OperationalError(codigo, "Paciente Inventado")))
    with pytest.raises(CommandError, match=f"no se trasladó nada.*{codigo}.*Repítelo") as e:
        trasladar(carpeta_inventada)   # alguien que entra a mirar choca con la carga
    assert "nventado" not in str(e.value) and not models.CorridaTraslado.objects.using(ALIAS).exists()


@con_base
def test_sin_la_migracion_lo_dice_sin_traza(carpeta_inventada):
    def sin_tabla(execute, sql, params, many, context):
        if "rce_x_equipo_en_django" in sql:
            raise ProgrammingError(1146, "Table doesn't exist")
        return execute(sql, params, many, context)

    with connections[ALIAS].execute_wrapper(sin_tabla):
        for hacer in (lambda: trasladar(carpeta_inventada), marcar):
            with pytest.raises(CommandError, match="migra"):
                hacer()


@con_base
@pytest.mark.parametrize("error", [OperationalError(2013, "Paciente Inventado"), InterfaceError("Paciente Inventado")])
def test_si_falla_despues_de_marcar_dice_que_la_marca_quedo(carpeta_inventada, monkeypatch, error):
    """Ningún comando la quita: no puede decir que no se marcó."""
    trasladar(carpeta_inventada)
    monkeypatch.setattr(bloqueo, "motivos", lambda a: (_ for _ in ()).throw(error))
    with pytest.raises(CommandError, match="SÍ quedó puesta") as e:
        marcar("--marcar")
    assert "nventado" not in str(e.value) and models.EquipoEnDjango.objects.using(ALIAS).exists()


@con_base
def test_si_la_conexion_se_corta_al_confirmar_no_asegura_nada(carpeta_inventada, monkeypatch):
    from contextlib import contextmanager

    from rce.logica import candado
    trasladar(carpeta_inventada)
    real = candado.bajo_candado

    @contextmanager
    def se_corta(*a):
        with real(*a):
            yield
        raise OperationalError(2013, "Lost connection")   # el COMMIT llegó, la respuesta no

    with monkeypatch.context() as m:
        m.setattr(candado, "bajo_candado", se_corta)
        with pytest.raises(CommandError, match="no se sabe si la marca quedó"):
            marcar("--marcar")
    assert "PUESTA" in marcar()
    monkeypatch.setattr(carga, "trasladar", lambda *a: (_ for _ in ()).throw(InterfaceError("x")))
    with pytest.raises(CommandError, match="no se sabe si el traslado"):
        trasladar(carpeta_inventada)


@con_bases
def test_al_abrir_bajan_las_correcciones_que_esperaron(settings, monkeypatch):
    from types import SimpleNamespace

    from movil import enlace
    repo.insertar("MOVIL_EVENTOS", {"id": "ev-1", "episodioId": "ep-1", "json": "{}"})
    correccion = {"id": "c-1", "corrige": "ev-1", "anula": True, "en": "2026-12-10 09:00", "recibido": "2026-12-10 09:01:00"}
    monkeypatch.setattr(enlace, "_kaptus", lambda: SimpleNamespace(
        correcciones_eventos=lambda p, ahora: {"ok": True, "correcciones": [correccion]}))
    monkeypatch.setattr(enlace, "activo", lambda: True)
    cache.clear()
    settings.RCE_SOLO_LECTURA = True
    assert enlace.traer_correcciones_rce(AHORA) == 0 and len(repo.leer("MOVIL_EVENTOS")) == 1
    settings.RCE_SOLO_LECTURA = False
    assert enlace.traer_correcciones_rce(AHORA) == 1 and len(repo.leer("MOVIL_EVENTOS")) == 2


# --- Comprobar y cargar bajo el mismo candado ------------------------------------------------------------------------------------------

@con_base
def test_comprueba_con_el_candado_tomado_y_en_la_misma_transaccion(exportacion, monkeypatch):
    from rce.logica import candado
    orden = []
    real_tomar, real_motivo = candado.tomar_en, bloqueo.motivo
    monkeypatch.setattr(candado, "tomar_en", lambda a, n, s: orden.append((a, n)) or real_tomar(a, n, s))
    monkeypatch.setattr(bloqueo, "motivo", lambda a: orden.append(connections[a].in_atomic_block) or real_motivo(a))
    carga.trasladar(exportacion, ALIAS)
    assert orden == [(ALIAS, "movil"), True]


@solo_mariadb
@pytest.mark.django_db(transaction=True, databases=["default", ALIAS])
def test_una_escritura_en_curso_hace_esperar_y_despues_se_ve(carpeta_inventada):
    """Alguien está guardando cuando parte el traslado: espera a que confirme y entonces se niega."""
    from rce.logica import candado
    trasladar(carpeta_inventada)
    tomado, partio = threading.Event(), threading.Event()

    def guarda():
        with candado.bajo_candado("movil", 10):
            _agrega()
            tomado.set()
            partio.wait(20)
            threading.Event().wait(1)
        return "guardó"

    def traslada():
        tomado.wait(20)
        partio.set()
        return trasladar(carpeta_inventada)

    guardo, error = en_hilos(guarda, traslada)
    assert guardo == "guardó" and isinstance(error, CommandError) and "TIMELINE" in str(error)
    assert repo.buscar("TIMELINE", "ID_HITO", "h-inventado")


@solo_mariadb
@pytest.mark.django_db(transaction=True, databases=["default", ALIAS])
def test_si_el_candado_no_se_suelta_no_traslada(carpeta_inventada, monkeypatch):
    from rce.logica import candado
    monkeypatch.setattr(carga, "ESPERA_CANDADO_S", 1)
    tomado, soltar = threading.Event(), threading.Event()

    def retiene():
        with transaction.atomic(using=ALIAS):
            candado.tomar("movil", 5)
            tomado.set()
            soltar.wait(30)

    def traslada():
        tomado.wait(20)
        try:
            return trasladar(carpeta_inventada)
        finally:
            soltar.set()

    error = en_hilos(retiene, traslada)[1]
    assert isinstance(error, CommandError) and "no se trasladó nada" in str(error)
    assert not models.CorridaTraslado.objects.using(ALIAS).exists()
