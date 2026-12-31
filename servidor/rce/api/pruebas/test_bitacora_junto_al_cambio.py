"""Cada cambio se guarda junto con su línea de bitácora, o no se guarda ninguno de los dos (decisión de Manuel,
13-dic-2026; diferencia deliberada con Diego, cuya auditoría «nunca rompe la operación»). Aquí «rota» es que tampoco se
puede escribir la bitácora de repuesto; con el repuesto sano se guarda (`test_repuesto.py`).

El recorrido usa los escenarios de paridad como catálogo de pedidos válidos: cada acción de escritura se pide primero
con la bitácora rota (no puede quedar NADA ni responder ok) y después sana. La lista de acciones sale del código, así
una acción nueva sin escenario hace fallar la prueba. Todo inventado."""
from contextlib import contextmanager

import pytest
from django.apps import apps
from django.contrib.auth import get_user_model
from django.db import OperationalError, connections, transaction
from django.db.backends.utils import CursorWrapper

from coordinacion.models import FallosCoordRce, SesionRce
from movil.models import Credencial
from movil.pruebas import paridad as paridad_movil
from rce.api import despachador, registro, solo_lectura
from rce.api.pruebas import paridad
from rce.api.pruebas.test_coordinacion import CLAVE, cuenta, entrar  # noqa: F401 — fixtures
from rce.api.pruebas.test_despachador import AHORA, KINE, con_bases, pedir, sesion  # noqa: F401 — fixtures
from rce.api.pruebas.test_equipos import JPEG, b64, fotos  # noqa: F401 — fixtures
from rce.api.pruebas.test_equipos import unidad as equipos_sembrados  # noqa: F401 — fixture
from rce.enrutador import ALIAS
from rce.logica import candado, equipos, indivisible, repo, repuesto
from rce.models import BitacoraRepuesto, RegistroAcceso, TareaEspejo

BITACORAS = ("AUDIT_LOG", "MOVIL_AUDITORIA")
# Desactivadas en Django: siempre responden error y no escriben.
DESACTIVADAS = {"COORD_PEDIR_CODIGO", "COORD_RECUPERAR"}
# Sin un paso que salga bien en los escenarios: abajo, test_foto_se_borra_si_la_bitacora_falla y test_claves_….
CON_PRUEBA_PROPIA = {"REGISTRAR_FALLA_VM", "COORD_RESTABLECER"}
ESCRIBEN = (solo_lectura.ESCRITURAS - DESACTIVADAS) | {"GENERAR_REM"}


def foto() -> dict:
    """Todo lo que hay en la base clínica y las claves y PIN de la otra."""
    salida = {m.__name__: list(m.objects.using(ALIAS).order_by("pk").values())
              for m in apps.get_app_config("rce").get_models() if m.__name__ != "Candado"}
    salida["claves"] = list(get_user_model().objects.order_by("pk").values("pk", "password"))
    for m in (FallosCoordRce, Credencial):
        salida[m.__name__] = list(m.objects.order_by("pk").values())
    salida["SesionRce"] = list(SesionRce.objects.order_by("pk").values("pk"))   # sin la hora del último uso
    return salida


def distintas(a: dict, b: dict) -> list:
    return [k for k in a if a[k] != b[k]]


@contextmanager
def bitacora_rota(hojas=BITACORAS, error=None, con_repuesto=False):
    """Las hojas de bitácora no se dejan escribir. El repuesto tampoco, salvo con `con_repuesto`."""
    real, real_repuesto = repo.insertar, repuesto.guardar

    def falla(hoja, fila):
        if hoja in hojas:
            raise error or RuntimeError("Paciente Inventado 1-9")
        return real(hoja, fila)

    def falla_repuesto(*a):
        raise error or RuntimeError("Paciente Inventado 1-9")

    repo.insertar = falla
    if not con_repuesto:
        repuesto.guardar = falla_repuesto
    try:
        yield
    finally:
        repo.insertar, repuesto.guardar = real, real_repuesto


@contextmanager
def falla_al_insertar(tabla: str, veces: int, error):
    """La base clínica rechaza el INSERT en `tabla` las primeras `veces`, desde el cursor (por debajo de todo)."""
    quedan, real = [veces], CursorWrapper._execute

    def _execute(self, sql, params, *resto):
        if quedan[0] and self.db.alias == ALIAS and sql.startswith("INSERT") and f'{tabla}' in sql.split("(")[0]:
            quedan[0] -= 1
            raise error
        return real(self, sql, params, *resto)

    CursorWrapper._execute = _execute
    try:
        yield quedan
    finally:
        CursorWrapper._execute = real


def interbloqueo_al_insertar(tabla: str, veces: int):
    """InnoDB elige esta transacción como víctima."""
    return falla_al_insertar(tabla, veces, OperationalError(1213, "Deadlock found when trying to get lock"))


@contextmanager
def se_deshace():
    """Cada escenario en su transacción, que al final se deshace: el recorrido entero cabe en una prueba."""
    with transaction.atomic(), transaction.atomic(using=ALIAS):
        yield
        transaction.set_rollback(True)
        transaction.set_rollback(True, using=ALIAS)


# --- 1. La pantalla: recorrido del catálogo -----------------------------------------------------------------------

@con_bases
def test_catalogo_de_la_pantalla_con_la_bitacora_rota_no_queda_nada(client):
    vistas, quedo = {}, []
    for familia in paridad.familias():
        for nombre in paridad.nombres(familia):
            esc, _ = paridad.cargar(familia, nombre)
            with se_deshace(), paridad.corrida(esc) as ctx:
                paridad.sembrar(ctx)
                crudas = []
                for paso in esc.get("pasos", []):
                    accion = paso.get("api")
                    probar = accion in ESCRIBEN and vistas.get(accion, 0) < 3
                    if probar:
                        antes = foto()
                        with bitacora_rota():
                            rota = paridad.ejecutar_paso(paso, ctx, client, crudas)
                        cambio = distintas(antes, foto())
                        if cambio:
                            quedo.append((familia, nombre, accion, cambio, rota.get("ok")))
                    medio = foto() if probar else None
                    r = paridad.ejecutar_paso(paso, ctx, client, crudas)
                    token = r.pop("_token", None)
                    crudas.append({**r, "data": {**r["data"], "token": token}} if token else r)
                    # Un ok que no cambió nada (un simulacro de unión, una ficha ya igual) no lleva línea.
                    if probar and r["ok"] and set(distintas(medio, foto())) - {"RegistroAcceso"}:
                        vistas[accion] = vistas.get(accion, 0) + 1
                        if rota["ok"]:
                            quedo.append((familia, nombre, accion, "respondió ok sin bitácora"))
    assert not quedo, quedo
    assert set(vistas) == ESCRIBEN - CON_PRUEBA_PROPIA, f"sin probar: {sorted(ESCRIBEN - set(vistas))}"


@con_bases
def test_catalogo_de_la_pantalla_un_rechazo_no_deja_cambios(client):
    """Toda respuesta ok:false de una escritura deja, a lo más, líneas de bitácora (y el registro de acceso)."""
    quedo = []
    for familia in paridad.familias():
        for nombre in paridad.nombres(familia):
            esc, _ = paridad.cargar(familia, nombre)
            with se_deshace(), paridad.corrida(esc) as ctx:
                paridad.sembrar(ctx)
                crudas = []
                for paso in esc.get("pasos", []):
                    escribe = paso.get("api") in solo_lectura.ESCRITURAS
                    antes = foto() if escribe else None
                    r = paridad.ejecutar_paso(paso, ctx, client, crudas)
                    token = r.pop("_token", None)
                    crudas.append({**r, "data": {**r["data"], "token": token}} if token else r)
                    if escribe and not r["ok"]:
                        otros = set(distintas(antes, foto())) - {"AuditLog", "RegistroAcceso"}
                        if otros:
                            quedo.append((familia, nombre, paso["api"], otros))
    assert not quedo, quedo


def test_toda_accion_que_no_es_lectura_va_en_la_transaccion_o_esta_nombrada():
    """Lista de permitidas: una acción nueva entra sola a la transacción."""
    for nombre in registro.portadas():
        fuera = despachador.modo_de(nombre) != "indivisible"
        assert fuera == ((nombre in solo_lectura.LECTURAS and nombre != "GENERAR_REM")
                         or nombre in despachador.EN_LA_OTRA_BASE), nombre
    assert despachador.EN_LA_OTRA_BASE == {"COORD_CAMBIAR_CLAVE", "COORD_RESTABLECER", "COORD_PIN_RESTABLECER"}


# --- 2. El celular: recorrido del catálogo ------------------------------------------------------------------------

# sincronizar tiene sus pruebas abajo. tensSincronizar escribe solo en la base `default` (tens.*), bajo el candado de
# TENS y sin la bitácora clínica: sus pruebas están en movil/pruebas/test_tens_sincronizar.py y tens/pruebas.
ESCRIBEN_MOVIL = solo_lectura.MOVIL_ESCRITURAS - {"sincronizar", "tensSincronizar"}


@con_bases
def test_catalogo_del_celular_con_la_bitacora_rota_no_queda_nada(client, settings):
    vistas, quedo = {}, []
    for nombre in paridad_movil.nombres():
        esc, grab = paridad_movil.cargar(nombre)
        with se_deshace(), paridad_movil.corrida(esc, settings) as ctx:
            paridad_movil.sembrar(ctx)
            for i, paso in enumerate(esc.get("pasos", [])):
                cuerpo = paso.get("post") if isinstance(paso.get("post"), dict) else {}
                accion = cuerpo.get("accion")
                ctx.acepto_registro = grab["pasos"][i].get("respuesta", {}).get("ok") is True
                probar = accion in ESCRIBEN_MOVIL and vistas.get(accion, 0) < 3 and not paso.get("candadoFalla")
                if probar:
                    antes = foto()
                    with bitacora_rota():
                        rota = paridad_movil.ejecutar_paso(paso, ctx, client)
                    cambio = distintas(antes, foto())
                    if cambio:
                        quedo.append((nombre, i, accion, cambio, rota))
                medio = foto() if probar else None
                r = paridad_movil.ejecutar_paso(paso, ctx, client)
                if probar and r.get("ok") and distintas(medio, foto()):
                    vistas[accion] = vistas.get(accion, 0) + 1
                    if rota != {"ok": False, "error": "OCUPADO_REINTENTAR"}:
                        quedo.append((nombre, i, accion, "no dijo reintentar", rota))
    assert not quedo, quedo
    assert set(vistas) == ESCRIBEN_MOVIL, f"sin probar: {sorted(ESCRIBEN_MOVIL - set(vistas))}"


# --- 3. El registro de accesos y el espejo, en la misma transacción -----------------------------------------------

@pytest.fixture
def unidad(db):
    for i in range(1, 6):
        repo.insertar("CAMAS_ESTADO", {"ID_CAMA": str(i), "OCUPADA": False})


def _ingreso(pedir, sesion):
    return pedir("INGRESAR_PACIENTE", {"idCama": "2", "nombre": "Paciente Inventada Dos", "edad": 50,
                                       "fechaIngreso": "2026-12-10", "firmaKine": "KU1",
                                       "codHospital": "CP-INV-2"}, token=sesion)


@con_bases
@pytest.mark.parametrize("accion", ["INGRESAR_PACIENTE", "GUARDAR_IDENTIFICACION"])
def test_si_falla_el_registro_de_accesos_y_su_repuesto_no_queda_el_cambio(pedir, sesion, unidad, accion):
    datos = {"idCama": "2", "nombre": "Paciente Inventada Dos", "edad": 50, "fechaIngreso": "2026-12-10",
             "firmaKine": "KU1", "codHospital": "CP-INV-2"}
    if accion == "GUARDAR_IDENTIFICACION":
        pid = pedir("INGRESAR_PACIENTE", datos, token=sesion)["data"]["patientId"]
        datos = {"idCama": "2", "patientId": pid, "nombre": "Otra Inventada", "rut": "", "edad": 51}
    antes = foto()
    with (falla_al_insertar(RegistroAcceso._meta.db_table, 1, OperationalError("tabla rota")),
          falla_al_insertar(BitacoraRepuesto._meta.db_table, 1, OperationalError("tabla rota"))):
        r = pedir(accion, datos, token=sesion)
    assert r["ok"] is False and not distintas(antes, foto())
    assert pedir(accion, datos, token=sesion)["ok"] is True
    assert len(foto()["RegistroAcceso"]) == len(antes["RegistroAcceso"]) + 1


@con_bases
def test_si_falla_la_bitacora_no_queda_la_tarea_del_espejo(pedir, sesion, unidad, settings):
    settings.RCE_ESPEJO = True
    antes = foto()
    with bitacora_rota():
        assert _ingreso(pedir, sesion)["ok"] is False
    assert not distintas(antes, foto())
    assert _ingreso(pedir, sesion)["ok"] is True
    hojas = set(TareaEspejo.objects.using(ALIAS).values_list("hoja", flat=True))
    assert {"CAMAS_ESTADO", "AUDIT_LOG"} <= hojas


@con_bases
def test_la_respuesta_dice_que_no_se_guardo(pedir, sesion, unidad):
    with bitacora_rota():
        r = _ingreso(pedir, sesion)
    assert r["codigo"] == "INTERNO" and "No se guardó nada" in r["error"] and "Inventad" not in r["error"]


@con_bases
def test_un_rechazo_con_la_bitacora_rota_sigue_diciendo_su_motivo(pedir, sesion):
    with bitacora_rota():
        r = pedir("SET_BANNER", {"tab": "G", "valor": "x" * 2001}, token=sesion)
    assert r["codigo"] == "VALIDACION" and "demasiado larga" in r["error"]


# --- 4. Interbloqueos: se reintenta acotado; nunca «ok» sin haber guardado -------------------------------------------

@con_bases
@pytest.mark.parametrize("tabla", ["rce_audit_log", "rce_timeline"])
def test_interbloqueo_una_vez_se_reintenta_y_guarda_una_sola_vez(pedir, sesion, unidad, monkeypatch, tabla):
    monkeypatch.setattr(indivisible, "PAUSA_S", 0)
    with interbloqueo_al_insertar(tabla, 1) as quedan:
        r = _ingreso(pedir, sesion)
    assert quedan == [0] and r["ok"] is True
    assert [f["ACCION"] for f in repo.leer("AUDIT_LOG")] == ["INGRESAR_PACIENTE"]
    assert len(repo.leer("TIMELINE")) == 1


@con_bases
@pytest.mark.parametrize("tabla", ["rce_audit_log", "rce_timeline"])
def test_interbloqueo_que_no_cede_responde_ocupado_y_no_guarda(pedir, sesion, unidad, monkeypatch, tabla):
    monkeypatch.setattr(indivisible, "PAUSA_S", 0)
    antes = foto()
    with interbloqueo_al_insertar(tabla, 99) as quedan:
        r = _ingreso(pedir, sesion)
    assert (r["ok"], r["codigo"]) == (False, "LOCK_TIMEOUT") and quedan == [99 - indivisible.INTENTOS]
    assert not distintas(antes, foto())


@con_bases
def test_interbloqueo_que_el_codigo_se_trago_tambien_se_ve(db, monkeypatch):
    """Varias funciones portadas siguen después de un error («como Diego»). Tras un 1213 la base ya deshizo todo: lo
    que siga no puede confirmarse a medias."""
    monkeypatch.setattr(indivisible, "PAUSA_S", 0)

    def hacer():
        repo.insertar("CONFIG", {"CLAVE": "A", "VALOR": "1"})
        try:
            repo.insertar("TIMELINE", {"ID_HITO": "h"})
        except OperationalError:
            pass
        return {"ok": True}

    with interbloqueo_al_insertar("rce_timeline", 99), pytest.raises(candado.Ocupado):
        indivisible.todo_o_nada(hacer)
    assert repo.leer("CONFIG") == []


@con_bases
def test_bitacora_rota_que_el_codigo_se_trago_tambien_deshace(db):
    from rce.logica import auditoria

    def hacer():
        repo.insertar("CONFIG", {"CLAVE": "A", "VALOR": "1"})
        try:
            auditoria.auditar(AHORA, accion="X")
        except Exception:  # noqa: BLE001
            pass
        return {"ok": True}

    with bitacora_rota(), pytest.raises(indivisible.BitacoraFallo):
        indivisible.todo_o_nada(hacer)
    assert repo.leer("CONFIG") == []


@con_bases
def test_transaccion_marcada_para_deshacer_nunca_responde_ok(db):
    """Django deshace en silencio al salir si un error de la base quedó tragado a mitad de camino."""
    def hacer():
        repo.insertar("CONFIG", {"CLAVE": "A", "VALOR": "1"})
        transaction.set_rollback(True, using=ALIAS)
        return {"ok": True}

    with pytest.raises(candado.Ocupado):
        indivisible.todo_o_nada(hacer)
    assert repo.leer("CONFIG") == []


@con_bases
def test_una_escritura_dentro_de_otra_que_falla_no_deja_restos(db):
    """El alta directa entrega antes la cola, en su misma transacción: si esa entrega lanza o dice que no, lo que
    alcanzó a escribir no puede irse con el alta."""
    def adentro(fin):
        def hacer():
            repo.insertar("CONFIG", {"CLAVE": "A", "VALOR": "1"})
            return fin()
        return hacer

    def afuera():
        with pytest.raises(ValueError):
            indivisible.todo_o_nada(adentro(lambda: int("x")))
        assert indivisible.todo_o_nada(adentro(lambda: {"ok": False})) == {"ok": False}
        repo.insertar("CONFIG", {"CLAVE": "B", "VALOR": "1"})
        return {"ok": True}

    assert indivisible.todo_o_nada(afuera) == {"ok": True}
    assert [f["CLAVE"] for f in repo.leer("CONFIG")] == ["B"]


# --- 5. Candados con nombre ------------------------------------------------------------------------------------------

@con_bases
def test_el_candado_se_toma_una_vez_aunque_la_accion_lo_vuelva_a_pedir(pedir, sesion, unidad, monkeypatch):
    real, tomados = candado._tomar, []
    monkeypatch.setattr(candado, "_tomar", lambda n, s: tomados.append(n) or real(n, s))
    assert _ingreso(pedir, sesion)["ok"] is True
    assert tomados == ["movil"]


@con_bases
def test_candado_ocupado_responde_lock_timeout(pedir, sesion, unidad, monkeypatch):
    def ocupado(nombre, espera_s):
        raise OperationalError(1205, "Lock wait timeout exceeded")

    monkeypatch.setattr(candado, "_tomar", ocupado)
    antes = foto()
    assert _ingreso(pedir, sesion)["codigo"] == "LOCK_TIMEOUT"
    assert not distintas(antes, foto())


# --- 6. REGISTRAR_FALLA_VM: la foto vive en el disco -----------------------------------------------------------------

def _falla(pedir, sesion):
    return pedir("REGISTRAR_FALLA_VM", {"idVm": "VM-1", "descripcion": "Fuga inventada", "fotoB64": b64(JPEG),
                                        "fotoMime": "image/jpeg"}, token=sesion)


@con_bases
def test_foto_se_borra_si_la_bitacora_falla(pedir, sesion, equipos_sembrados, fotos):
    antes = foto()
    with bitacora_rota():
        assert _falla(pedir, sesion)["ok"] is False
    assert not distintas(antes, foto()) and list(fotos.iterdir()) == []


@con_bases
def test_foto_con_un_interbloqueo_queda_una_sola(pedir, sesion, equipos_sembrados, fotos, monkeypatch):
    monkeypatch.setattr(indivisible, "PAUSA_S", 0)
    with interbloqueo_al_insertar("rce_audit_log", 1):
        r = _falla(pedir, sesion)
    assert r["ok"] is True
    assert [x.name for x in fotos.iterdir()] == [r["data"]["fotoUrl"].split(":")[1]]
    assert len(repo.leer("FALLAS_VM")) == 1


@con_bases
def test_foto_no_se_borra_si_la_fila_si_quedo_o_no_se_puede_saber(equipos_sembrados, fotos, monkeypatch):
    """Un corte justo al confirmar no dice si la base guardó: se mira, y en la duda la foto se queda (sobrar es
    inofensivo; faltar deja una referencia rota)."""
    fotos.mkdir()
    ruta = fotos / "FALLA_1.jpg"
    ruta.write_bytes(JPEG)
    repo.insertar("FALLAS_VM", {"ID_FALLA": "FALLA_1"})
    equipos.borrar_foto_si_no_quedo(ruta, "FALLA_1")
    assert ruta.exists()
    with monkeypatch.context() as m:
        m.setattr(repo, "buscar_fila", lambda *a: (_ for _ in ()).throw(OperationalError(2013, "Lost connection")))
        equipos.borrar_foto_si_no_quedo(ruta, "FALLA_2")
    assert ruta.exists()
    equipos.borrar_foto_si_no_quedo(ruta, "FALLA_2")
    assert not ruta.exists()


# --- 7. Claves y PIN: el cambio vive en la otra base ----------------------------------------------------------------

@con_bases
def test_claves_de_coordinacion_sin_bitacora_no_cambian(pedir, sesion, entrar, cuenta):  # noqa: F811
    from coordinacion.cuentas import permiso_administrar
    repo.insertar("KINESIOLOGOS", {"FIRMA": "OTR", "NOMBRE": "Otra Inventada", "EMAIL": "otra@inventado.test",
                                   "ACTIVO": True})
    otra = get_user_model().objects.create_user(username="otra@inventado.test", email="otra@inventado.test",
                                                password=CLAVE)
    otra.user_permissions.add(permiso_administrar())
    token = entrar()["data"]["token"]
    for accion, datos in (("COORD_RESTABLECER", {"usuario": "otra@inventado.test"}),
                          ("COORD_CAMBIAR_CLAVE", {"actual": CLAVE, "nueva": "otra-clave-inventada-9"})):
        antes = foto()
        with bitacora_rota():
            r = pedir(accion, {"token": token, **datos}, token=sesion)
        assert r["codigo"] == "INTERNO" and "No se guardó nada" in r["error"] and not distintas(antes, foto())
        assert pedir(accion, {"token": token, **datos}, token=sesion)["ok"] is True
        assert distintas(antes, foto())


@con_bases
def test_si_la_otra_base_no_confirma_queda_la_linea_y_nunca_el_cambio_solo(pedir, sesion, monkeypatch):
    """No hay transacción común. Orden elegido: la línea se confirma primero y la clave después; el único descuadre
    posible es una línea sin cambio."""
    from datetime import timedelta

    from django.db import DEFAULT_DB_ALIAS

    from movil import ingreso
    orden = []
    for alias in (DEFAULT_DB_ALIAS, ALIAS):
        conexion = connections[alias]
        real = conexion.savepoint_commit
        monkeypatch.setattr(conexion, "savepoint_commit",
                            lambda sid, real=real, alias=alias: orden.append(alias) or real(sid))
    repo.insertar("MOVIL_USUARIOS", {"correo": KINE, "nombre": "Kine Uno Inventada"})
    orden.clear()
    assert ingreso.emitir_pin_temporal(KINE, AHORA + timedelta(minutes=1))
    assert orden[-1] == DEFAULT_DB_ALIAS and ALIAS in orden
