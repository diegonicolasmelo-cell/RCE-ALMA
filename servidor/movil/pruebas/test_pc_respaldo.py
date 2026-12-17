"""El permiso del PC de respaldo (`movil/pc_respaldo.py`, MOVIL_PC_RESPALDO). Todo inventado."""
import json
from datetime import timedelta

import pytest

from movil import pc_respaldo, puerta
from movil.models import PcRespaldo, Sesion
from movil.pruebas.conftest import AHORA, KINE, auditoria, con_bases
from movil.pruebas.test_huella import CLAVE, COORD, IP, crear_clave, entrar, llamar
from rce.logica import config, indivisible, repo, repuesto
from rce.models import RegistroAcceso

ADMIN = "admin@inventado.test"
R1, R2, R3 = "11.111.111-1", "22.222.222-2", "12.345.678-5"
ACCIONES = ("respaldoAutorizar", "respaldoListar", "respaldoQuitar", "respaldoLeer", "respaldoRun")
INVALIDO = {"ok": False, "error": "PERMISO_INVALIDO"}


@pytest.fixture
def encendido(settings, llaves):
    settings.MOVIL_SIN_LLAVE = settings.MOVIL_PC_RESPALDO = True
    settings.MOVIL_PRIMER_PIN = "temporal"
    for correo, rol, admin in ((KINE, "KINE_CLINICO", ""), (COORD, "COORDINACION", ""), (ADMIN, "KINE_CLINICO", "SI")):
        repo.insertar("MOVIL_USUARIOS", {"correo": correo, "nombre": f"Persona Inventada {rol}", "rol": rol, "admin": admin})
        crear_clave(correo)


def dar(correo=COORD, pin=CLAVE, nombre="PC bodega", ahora=AHORA):
    return llamar("respaldoAutorizar", sesion=entrar(correo, ahora=ahora)["sesion"], pin=pin, nombre=nombre, ahora=ahora)


@pytest.fixture
def permiso(encendido):
    r = dar()
    assert r["ok"], r
    Sesion.objects.all().delete()   # desde aquí nadie tiene la sesión abierta
    return r["permiso"]


def subir(hoja, id_, episodio, en="2026-12-09T12:00:00.000Z", **extra):
    j = {"id": id_, "episodioId": episodio, "registradoEn": en, **extra}
    repo.insertar({"episodios": "MOVIL_EPISODIOS", "apk": "MOVIL_APK"}[hoja],
                  {"id": id_, "episodioId": episodio, "registradoEn": en, "json": json.dumps(j)})


def en_cama(cama, pid, rut):
    repo.insertar("CAMAS_ESTADO", {"ID_CAMA": cama, "OCUPADA": True, "PATIENT_ID": pid, "RUT": rut, "NOMBRE": "Persona Inventada"})


def egresado(pid, rut, fecha):
    repo.insertar("ARCHIVO_PACIENTES", {"ID_ARCHIVO": f"a-{pid}-{fecha}-{rut}", "PATIENT_ID": pid, "RUT": rut,
                                        "NOMBRE": "Persona Inventada", "FECHA_EGRESO": fecha})


@pytest.fixture
def unidad(db):
    """ep-1 en cama, rce-P2 egresado ayer, ep-3 egresado hace mucho, ep-4 en cama y sin APK."""
    subir("episodios", "ep-1#1", "ep-1", cama="UCI-01", pidRce="P1")
    subir("episodios", "rce-P2#1", "rce-P2", cama="UCI-02")
    subir("episodios", "ep-3#1", "ep-3", cama="UCI-03", pidRce="P3")
    subir("episodios", "ep-4#1", "ep-4", cama="UCI-04", pidRce="P4")
    for ep in ("ep-1", "rce-P2", "ep-3"):
        subir("apk", f"apk-{ep}", ep)
    en_cama("UCI-01", "P1", R1)
    egresado("P2", R2, "2026-12-09")
    egresado("P3", R3, "2026-10-01")
    en_cama("UCI-04", "P4", R3)


def pedir_run(permiso, *episodios, ahora=AHORA):
    return llamar("respaldoRun", permiso=permiso, episodios=list(episodios), ahora=ahora)


def ruts(r):
    assert r["ok"], r
    return {x["episodioId"]: x["rut"] for x in r["runs"]}


# --- Apagado ---------------------------------------------------------------------------------------------------------

@con_bases
@pytest.mark.parametrize("sin_llave,exigir,encendida", [(True, False, False), (False, False, True)])
def test_apagado_o_sin_sesion_exigida_no_existe(encendido, settings, sin_llave, exigir, encendida):
    settings.MOVIL_SIN_LLAVE, settings.MOVIL_EXIGIR_SESION, settings.MOVIL_PC_RESPALDO = sin_llave, exigir, encendida
    from movil.pruebas.conftest import LLAVE_APP
    for accion in ACCIONES:
        assert llamar(accion, token=LLAVE_APP) == {"ok": False, "error": "ACCION_DESCONOCIDA"}


# --- Dar y quitar ----------------------------------------------------------------------------------------------------

@con_bases
@pytest.mark.parametrize("correo", [COORD, ADMIN])
def test_lo_da_coordinacion_o_un_administrador_y_se_guarda_solo_su_huella(encendido, correo):
    r = dar(correo)
    assert r["ok"] and len(r["permiso"]) == 64
    fila = PcRespaldo.objects.get()
    assert r["permiso"] not in (fila.huella, fila.nombre) and fila.dado_por == correo
    assert (correo, "pc_respaldo_autorizado", f"{PcRespaldo.objects.get().pk} · PC bodega") in auditoria()
    assert r["permiso"] not in json.dumps(auditoria())


@con_bases
def test_un_kinesiologo_no_lo_da_ni_lo_ve_ni_lo_quita(encendido):
    assert dar(KINE) == {"ok": False, "error": "NO_AUTORIZADO"}
    dar()
    s = entrar(KINE)["sesion"]
    assert llamar("respaldoListar", sesion=s)["error"] == "NO_AUTORIZADO"
    assert llamar("respaldoQuitar", sesion=s, id=PcRespaldo.objects.get().pk)["error"] == "NO_AUTORIZADO"
    assert PcRespaldo.objects.get().quitado_en is None


@con_bases
def test_pide_la_sesion_la_clave_y_un_nombre(encendido):
    assert llamar("respaldoAutorizar", pin=CLAVE, nombre="PC")["error"] == "SESION_INVALIDA"
    assert dar(pin="otra-clave-1")["error"] == "PIN_INCORRECTO"
    assert dar(nombre="  ")["error"] == "FALTA_NOMBRE"
    assert not PcRespaldo.objects.exists()


@con_bases
def test_a_lo_mas_tres_vivos(encendido):
    for _ in range(pc_respaldo.MAX_PC):
        assert dar()["ok"]
    assert dar()["error"] == "RESPALDO_TOPE"


@con_bases
def test_quitarlo_lo_corta_de_inmediato(permiso, unidad):
    assert ruts(pedir_run(permiso, "ep-1")) == {"ep-1": R1.replace(".", "")}
    s = entrar(COORD)["sesion"]
    lista = llamar("respaldoListar", sesion=s)["equipos"]
    assert [(e["nombre"], e["dadoPor"]) for e in lista] == [("PC bodega", COORD)] and permiso not in json.dumps(lista)
    assert llamar("respaldoQuitar", sesion=s, id=lista[0]["id"]) == {"ok": True, "equipos": []}
    assert pedir_run(permiso, "ep-1") == INVALIDO
    assert llamar("respaldoLeer", permiso=permiso) == INVALIDO
    assert (COORD, "pc_respaldo_quitado", f"{lista[0]['id']} · PC bodega") in auditoria()
    assert llamar("respaldoQuitar", sesion=s, id=lista[0]["id"])["error"] == "RESPALDO_NO_EXISTE"


# --- No vence con el turno, pero sí sin uso --------------------------------------------------------------------------

@con_bases
def test_no_vence_con_el_turno_y_se_apaga_solo_sin_uso(permiso, unidad):
    for dias in (1, 29, 57):   # cada uso lo renueva
        assert llamar("respaldoLeer", permiso=permiso, ahora=AHORA + timedelta(days=dias))["ok"]
    for minutos in (0, 1, 120):   # insistir no lo revive
        assert llamar("respaldoLeer", permiso=permiso, ahora=AHORA + timedelta(days=57 + 31, minutes=minutos)) == INVALIDO
    assert [x[1] for x in auditoria()].count("pc_respaldo_rechazado") == 1


@con_bases
@pytest.mark.parametrize("malo", [None, "", "x" * 64, 5, ["a"], {"a": 1}])
def test_un_permiso_cualquiera_no_sirve(permiso, unidad, malo):
    assert llamar("respaldoLeer", permiso=malo) == INVALIDO
    assert llamar("respaldoRun", permiso=malo, episodios=["ep-1"]) == INVALIDO


# --- Lo que entrega --------------------------------------------------------------------------------------------------

@con_bases
def test_solo_baja_los_episodios_con_apk(permiso, unidad):
    r = llamar("respaldoLeer", permiso=permiso)
    assert {e["episodioId"] for e in r["episodios"]} == {a["episodioId"] for a in r["apk"]} == {"ep-1", "rce-P2"}   # ep-3 egresó hace más del plazo
    assert set(r) == {"ok", "episodios", "apk", "epoca", "servidorEn"}
    for dato in ("11.111.111", "11111111", "Persona Inventada"):
        assert dato not in json.dumps(r, ensure_ascii=False)


@con_bases
def test_con_desde_trae_lo_nuevo_y_la_ficha_vieja_de_quien_recibe_su_primera_apk(permiso, unidad):
    subir("apk", "apk-ep-4", "ep-4", en="2026-12-10T14:00:00.000Z")
    r = llamar("respaldoLeer", permiso=permiso, desde="2026-12-10T13:00:00.000Z")
    assert [a["id"] for a in r["apk"]] == ["apk-ep-4"] and [e["id"] for e in r["episodios"]] == ["ep-4#1"]


@con_bases
def test_run_de_quien_esta_en_cama_o_egreso_hace_poco_y_tiene_apk(permiso, unidad):
    r = ruts(pedir_run(permiso, "ep-1", "rce-P2", "ep-3", "ep-4", "no-existe"))
    assert r == {"ep-1": "11111111-1", "rce-P2": "22222222-2"}   # ep-3 egresó hace más del plazo; ep-4 no tiene APK
    fila = RegistroAcceso.objects.using("rce").get()
    assert (fila.quien, fila.accion, fila.desde) == (f"pc-respaldo:{PcRespaldo.objects.get().pk}:PC bodega", "respaldoRun", IP)
    assert sorted(fila.episodios) == ["P1", "P2"]


@con_bases
def test_el_plazo_se_puede_ampliar(permiso, unidad, settings):
    settings.MOVIL_RESPALDO_DIAS_EGRESO = 90
    assert ruts(pedir_run(permiso, "ep-3")) == {"ep-3": "12345678-5"}


@con_bases
def test_sin_registro_de_accesos_no_sale_ningun_rut(permiso, unidad, monkeypatch):
    def roto(*a, **k):
        raise RuntimeError("inventado")
    monkeypatch.setattr(repuesto, "anotar", roto)
    with pytest.raises(indivisible.BitacoraFallo):
        pc_respaldo.runs({"permiso": permiso, "episodios": ["ep-1"]}, AHORA, IP)


@con_bases
def test_sin_bitacora_no_se_da_pero_si_se_quita(permiso, unidad, monkeypatch):
    def roto(*a, **k):
        raise RuntimeError("inventado")
    s = entrar(COORD)["sesion"]
    pk = PcRespaldo.objects.get().pk
    monkeypatch.setattr(repuesto, "anotar", roto)
    with pytest.raises(indivisible.BitacoraFallo):
        pc_respaldo.autorizar({"sesion": s, "pin": CLAVE, "nombre": "PC dos"}, AHORA, IP)
    assert PcRespaldo.objects.count() == 1
    assert llamar("respaldoQuitar", sesion=s, id=pk) == {"ok": True, "equipos": []}
    monkeypatch.undo()
    assert PcRespaldo.objects.get().quitado_en is not None


@con_bases
def test_la_cama_no_decide_y_ante_la_duda_no_hay_rut(permiso, unidad):
    """Otro paciente en la misma cama no presta su RUT; dos RUT para un mismo episodio, o uno malo, tampoco salen."""
    subir("episodios", "ep-5#1", "ep-5", cama="UCI-01", pidRce="P5")
    subir("episodios", "ep-6#1", "ep-6", cama="UCI-06", pidRce="P6")
    subir("episodios", "ep-7#1", "ep-7", cama="UCI-07", pidRce="P7")
    for ep in ("ep-5", "ep-6", "ep-7"):
        subir("apk", f"apk-{ep}", ep)
    egresado("P6", R1, "2026-12-08")
    egresado("P6", R2, "2026-12-09")
    en_cama("UCI-07", "P7", "NN")
    assert ruts(pedir_run(permiso, "ep-5", "ep-6", "ep-7")) == {}
    assert not RegistroAcceso.objects.using("rce").exists()


@con_bases
def test_una_ficha_con_dos_pacientes_no_entrega_rut_ni_manda_un_reloj_adelantado(permiso, unidad):
    """El vínculo lo escribe el celular: un error o un reloj malo no puede dejar la hoja con el RUT de otro."""
    subir("episodios", "ep-1#9", "ep-1", en="2099-01-01T00:00:00.000Z", cama="UCI-04", pidRce="P4")
    r = pedir_run(permiso, "ep-1")
    assert r["runs"] == [{"episodioId": "ep-1", "pid": "P1", "rut": "11111111-1"}]
    subir("episodios", "ep-1#2", "ep-1", en="2026-12-10T12:00:00.000Z", cama="UCI-04", pidRce="P4")
    subir("episodios", "rce-P2#2", "rce-P2", en="2026-12-10T12:00:00.000Z", cama="UCI-04", pidRce="P4")
    assert ruts(pedir_run(permiso, "ep-1", "rce-P2")) == {}


@con_bases
def test_no_baja_la_historia_de_quien_egreso_hace_mucho(permiso, unidad):
    subir("episodios", "ep-8#1", "ep-8", cama="UCI-08", pidRce="P8")               # el RCE no lo conoce
    subir("apk", "apk-ep-8", "ep-8", en="2026-10-01T12:00:00.000Z")
    subir("episodios", "ep-9#1", "ep-9", cama="UCI-09")                            # sin vincular todavía
    subir("apk", "apk-ep-9", "ep-9")
    r = llamar("respaldoLeer", permiso=permiso)
    assert {e["episodioId"] for e in r["episodios"]} == {"ep-1", "rce-P2", "ep-9"}


@con_bases
def test_el_uso_deja_una_linea_por_dia_y_probar_uno_quitado_tambien(permiso, unidad):
    def lineas(accion):
        return [x for x in auditoria() if x[1] == accion]
    for horas in (1, 2, 3):
        llamar("respaldoLeer", permiso=permiso, ahora=AHORA + timedelta(hours=horas))
    assert [x[2] for x in lineas("pc_respaldo_uso")] == [IP]
    llamar("respaldoLeer", permiso=permiso, ahora=AHORA + timedelta(days=1))
    assert len(lineas("pc_respaldo_uso")) == 2
    dia2 = AHORA + timedelta(days=2)
    llamar("respaldoLeer", permiso=permiso, ahora=dia2)   # usado y quitado el mismo día: el rechazo igual se anota
    llamar("respaldoQuitar", sesion=entrar(COORD, ahora=dia2)["sesion"], id=PcRespaldo.objects.get().pk, ahora=dia2)
    for _ in range(3):
        assert llamar("respaldoLeer", permiso=permiso, ahora=dia2) == INVALIDO
    assert len(lineas("pc_respaldo_rechazado")) == 1


@con_bases
def test_un_permiso_copiado_se_ve_por_su_otra_ip_y_no_llena_la_auditoria(permiso, unidad):
    def usar(ip, horas=0):
        return pc_respaldo.leer({"permiso": permiso}, AHORA + timedelta(hours=horas), ip)
    for _ in range(3):
        assert usar("10.0.0.1")["ok"] and usar("10.0.0.2", 1)["ok"]
    assert [x[2] for x in auditoria() if x[1] == "pc_respaldo_uso"] == ["10.0.0.1", "10.0.0.2"]
    for n in range(3, 40):
        assert usar(f"2001:0db8:85a3:0000:0000:8a2e:0370:{n:04d}")["ok"]
    assert len([x for x in auditoria() if x[1] == "pc_respaldo_uso"]) == pc_respaldo.MAX_RASTRO
    PcRespaldo.objects.get().full_clean()   # el rastro cabe en su columna


@con_bases
@pytest.mark.parametrize("fecha", ["", "sin fecha"])
def test_con_la_fecha_de_egreso_ilegible_baja_la_hoja_reciente_sin_rut(permiso, unidad, fecha):
    egresado("P7", R3, fecha)
    subir("episodios", "ep-7#1", "ep-7", cama="UCI-07", pidRce="P7")
    subir("apk", "apk-ep-7", "ep-7")
    assert "ep-7" in {e["episodioId"] for e in llamar("respaldoLeer", permiso=permiso)["episodios"]}
    assert ruts(pedir_run(permiso, "ep-7")) == {}


@con_bases
@pytest.mark.parametrize("nombre", [5, {"a": 1}, "\x00", " \n "])
def test_nombres_raros(encendido, nombre):
    assert dar(nombre=nombre)["error"] == "FALTA_NOMBRE"


@con_bases
def test_un_emoji_partido_no_rompe(encendido):
    assert dar(nombre="PC \ud83d")["ok"]


@con_bases
def test_no_una_estadia_unida_o_borrada(permiso, unidad):
    config.fijar_propiedad("MOVIL_REASIGNADOS", json.dumps([{"de": "ep-1", "a": "rce-P2"}]), AHORA)
    config.fijar_propiedad("MOVIL_EPISODIOS_BORRADOS", json.dumps(["rce-P2"]), AHORA)
    assert ruts(pedir_run(permiso, "ep-1", "rce-P2")) == {}
    assert {e["episodioId"] for e in llamar("respaldoLeer", permiso=permiso)["episodios"]} == set()


@con_bases
def test_pedidos_raros_no_rompen(permiso, unidad):
    for raro in (None, "ep-1", {"a": 1}, [None, 5, ["ep-1"]], []):
        assert llamar("respaldoRun", permiso=permiso, episodios=raro) == {"ok": True, "runs": []}


# --- Para lo que no sirve --------------------------------------------------------------------------------------------

@con_bases
def test_el_permiso_no_abre_ninguna_otra_accion(permiso, unidad):
    libres = set(puerta._SIN_SESION) | {"registrarLlaves"} | set(puerta._IDENTIDAD)
    for accion in set(puerta.ACCIONES) - libres:
        r = llamar(accion, permiso=permiso, sesion=permiso, pase=permiso)
        assert r["ok"] is False and r["error"] in ("SESION_INVALIDA", "ACCION_DESCONOCIDA", "REGISTRO_CERRADO"), (accion, r)
    for accion in puerta._IDENTIDAD:
        assert llamar(accion, permiso=permiso, token=permiso)["ok"] is False


@con_bases
def test_una_sesion_no_hace_de_permiso(permiso, unidad):
    assert pedir_run(entrar(COORD)["sesion"], "ep-1") == INVALIDO
