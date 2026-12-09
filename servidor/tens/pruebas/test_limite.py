"""Límite de intentos por tiempo y por origen (etapa 2, Tarea 3; diferencia deliberada 6; foco de revisión 3 y 5).

Pasado el límite, `entrar` y `activar` responden OCUPADO_REINTENTAR sin revisar el PIN ni el código y se audita
`limite`. Cuentan como fallo solo las respuestas PIN, CODIGO y SIN_ACTIVAR (claves `f:o:<origen>` y
`f:c:#<sha256 del correo>`); toda petición cuenta para `p:o:<origen>`. Sin origen (`procesar(cuerpo, ahora)`, la paridad y
las pruebas de la etapa 1) no hay límite."""
from datetime import timedelta

import pytest

from tens.models import Auditoria, Intento, Persona
from tens.pruebas.conftest import LLAVE, PIN
from tens.pruebas.fabrica import f
from tens.servicio import coordinacion, limite
from tens.servicio.procesar import procesar
from tens.vistas import origen_de

AHORA = f(8, 12)
OCUPADO = {"ok": False, "error": "OCUPADO_REINTENTAR"}
CORREO = "tens1@e.test"


@pytest.fixture
def activa(persona_activa):
    return persona_activa(CORREO)


def entrar(correo, pin=PIN):
    return {"llave": LLAVE, "accion": "entrar", "correo": correo, "pin": pin}


def activar(correo, codigo, pin=PIN):
    return {"llave": LLAVE, "accion": "activar", "correo": correo, "codigo": codigo, "pin": pin}


def _veinte_fallos(origen, ahora=AHORA):
    for i in range(20):
        r = procesar(entrar(f"x{i}@e.test", "0000"), ahora, origen=origen)
        assert r == {"ok": False, "error": "PIN"}


# ---------------------------------------------------------------------------
# Fallos por origen
# ---------------------------------------------------------------------------

def test_veinte_fallos_desde_un_origen_cortan_entrar(activa):
    _veinte_fallos("10.0.0.1")
    r = procesar(entrar(CORREO), AHORA, origen="10.0.0.1")
    assert r == OCUPADO
    assert Auditoria.objects.filter(accion="limite").exists()
    assert not Auditoria.objects.filter(accion="entrar", en=AHORA).exists()


def test_diecinueve_fallos_aun_dejan_entrar(activa):
    for i in range(19):
        procesar(entrar(f"x{i}@e.test", "0000"), AHORA, origen="10.0.0.1")
    assert procesar(entrar(CORREO), AHORA, origen="10.0.0.1")["ok"] is True


def test_otro_origen_no_queda_cortado(activa):
    _veinte_fallos("10.0.0.1")
    assert procesar(entrar(CORREO), AHORA, origen="10.0.0.2")["ok"] is True


def test_la_ventana_vence(activa):
    _veinte_fallos("10.0.0.1")
    assert procesar(entrar(CORREO), AHORA + timedelta(minutes=15), origen="10.0.0.1") == OCUPADO
    despues = AHORA + timedelta(minutes=15, milliseconds=1)
    assert procesar(entrar(CORREO), despues, origen="10.0.0.1")["ok"] is True


def test_el_corte_tambien_vale_para_activar(activa):
    _veinte_fallos("10.0.0.1")
    codigo = coordinacion.codigo_activacion(CORREO, AHORA)
    assert procesar(activar(CORREO, codigo, "5678"), AHORA, origen="10.0.0.1") == OCUPADO
    p = Persona.objects.get(pk=activa.pk)
    assert p.codigo_huella != ""  # el código no se gastó: ni siquiera se revisó


def test_codigo_y_sin_activar_cuentan_como_fallo(llave, dotacion):
    # dotacion: tens1@ensayo.cl y tens2@ensayo.cl sin activar → entrar responde SIN_ACTIVAR
    for _ in range(10):
        assert procesar(entrar("tens1@ensayo.cl"), AHORA, origen="10.0.0.9") == {"ok": False, "error": "SIN_ACTIVAR"}
    for _ in range(10):
        r = procesar(activar("tens2@ensayo.cl", "MALO0000"), AHORA, origen="10.0.0.9")
        assert r["error"] in ("CODIGO", "BLOQUEADA")
    assert Intento.objects.filter(clave="f:o:10.0.0.9").count() == 14  # 10 SIN_ACTIVAR + 4 CODIGO (el 5.º responde BLOQUEADA)
    # 10 SIN_ACTIVAR de tens1@ensayo.cl: su correo llegó al límite por correo
    assert procesar(entrar("tens1@ensayo.cl"), AHORA, origen="10.0.0.8") == OCUPADO


def test_bloqueada_y_desactivada_no_cuentan_como_fallo(activa):
    Persona.objects.filter(pk=activa.pk).update(bloqueada=True)
    for _ in range(25):
        assert procesar(entrar(CORREO), AHORA, origen="10.0.0.1")["error"] == "BLOQUEADA"
    assert not Intento.objects.filter(clave__startswith="f:").exists()


# ---------------------------------------------------------------------------
# Fallos por correo
# ---------------------------------------------------------------------------

def test_diez_fallos_por_correo_cortan_aunque_cambie_el_origen(llave, db):
    for i in range(10):
        assert procesar(entrar("Nadie@E.test ", "0000"), AHORA, origen=f"10.0.1.{i}")["error"] == "PIN"
    assert procesar(entrar("nadie@e.test", "0000"), AHORA, origen="10.0.2.1") == OCUPADO
    # otro correo desde ese mismo origen nuevo no queda cortado
    assert procesar(entrar("otra@e.test", "0000"), AHORA, origen="10.0.2.1")["error"] == "PIN"


def test_fallos_por_correo_cortan_a_la_persona_aunque_su_pin_sea_correcto(activa):
    for i in range(10):  # cada 4 se desbloquea a mano para que todos respondan PIN y no BLOQUEADA
        if i % 4 == 0:
            Persona.objects.filter(pk=activa.pk).update(bloqueada=False, fallos=0)
        assert procesar(entrar(CORREO, "0000"), AHORA, origen=f"10.0.1.{i}")["error"] == "PIN"
    Persona.objects.filter(pk=activa.pk).update(bloqueada=False, fallos=0)
    assert procesar(entrar(CORREO), AHORA, origen="10.0.9.9") == OCUPADO


def test_limite_no_suma_al_contador_de_pin(activa):
    _veinte_fallos("10.0.0.1")
    for _ in range(3):
        assert procesar(entrar(CORREO, "9999"), AHORA, origen="10.0.0.1") == OCUPADO
    p = Persona.objects.get(pk=activa.pk)
    assert p.fallos == 0 and p.bloqueada is False


# ---------------------------------------------------------------------------
# Peticiones por origen
# ---------------------------------------------------------------------------

def test_peticiones_por_origen_cortan_toda_accion(llave, db, settings):
    settings.KAPTUS_LIMITE_PETICIONES_ORIGEN = (5, timedelta(minutes=1))
    for _ in range(5):
        assert procesar({"llave": LLAVE, "accion": "salir", "sesion": "x"}, AHORA, origen="10.0.0.1") == {"ok": True}
    assert procesar({"llave": LLAVE, "accion": "salir", "sesion": "x"}, AHORA, origen="10.0.0.1") == OCUPADO
    assert procesar({"llave": "mala", "accion": "salir"}, AHORA, origen="10.0.0.1") == OCUPADO
    assert procesar({"llave": LLAVE, "accion": "salir", "sesion": "x"}, AHORA, origen="10.0.0.2") == {"ok": True}
    un_minuto = AHORA + timedelta(minutes=1, milliseconds=1)
    assert procesar({"llave": LLAVE, "accion": "salir", "sesion": "x"}, un_minuto, origen="10.0.0.1") == {"ok": True}


def test_toda_peticion_cuenta_aunque_la_llave_sea_mala(llave, db):
    procesar({"llave": "mala", "accion": "entrar"}, AHORA, origen="10.0.0.1")
    procesar("no es dict", AHORA, origen="10.0.0.1")
    assert Intento.objects.filter(clave="p:o:10.0.0.1").count() == 2


def test_valores_del_plan_en_settings():
    from django.conf import settings

    assert settings.KAPTUS_LIMITE_FALLOS_ORIGEN == (20, timedelta(minutes=15))
    assert settings.KAPTUS_LIMITE_FALLOS_CORREO == (10, timedelta(minutes=15))
    assert settings.KAPTUS_LIMITE_PETICIONES_ORIGEN == (600, timedelta(minutes=1))


# ---------------------------------------------------------------------------
# Sin origen: como la etapa 1 (paridad)
# ---------------------------------------------------------------------------

def test_sin_origen_no_hay_limite_ni_filas(activa):
    for i in range(25):
        procesar(entrar(f"x{i}@e.test", "0000"), AHORA)
    assert procesar(entrar(CORREO), AHORA)["ok"] is True
    assert not Intento.objects.exists()


# ---------------------------------------------------------------------------
# limite.excedido / anotar / limpiar
# ---------------------------------------------------------------------------

@pytest.mark.django_db
def test_excedido_cuenta_dentro_de_la_ventana():
    for _ in range(3):
        limite.anotar("f:o:1.1.1.1", AHORA)
    ventana = timedelta(minutes=15)
    assert limite.excedido("f:o:1.1.1.1", AHORA, 3, ventana) is True
    assert limite.excedido("f:o:1.1.1.1", AHORA, 4, ventana) is False
    assert limite.excedido("F:O:1.1.1.1", AHORA, 3, ventana) is False  # la clave distingue mayúsculas
    assert limite.excedido("f:o:1.1.1.1", AHORA + ventana + timedelta(milliseconds=1), 1, ventana) is False


@pytest.mark.django_db
def test_limpiar_borra_lo_de_mas_de_24_horas():
    limite.anotar("p:o:a", AHORA - timedelta(hours=24, milliseconds=1))
    limite.anotar("p:o:a", AHORA - timedelta(hours=24))
    limite.anotar("p:o:a", AHORA)
    assert limite.limpiar(AHORA) == 1
    assert Intento.objects.count() == 2


@pytest.mark.django_db
def test_clave_larga_se_resume_y_cabe():
    larga = limite.clave("f:c:", "x" * 5000 + "@e.test")
    assert len(larga) <= 200 and larga.startswith("f:c:#")
    assert limite.clave("p:o:", "10.0.0.1") == "p:o:10.0.0.1"
    limite.anotar(larga, AHORA)
    assert limite.excedido(larga, AHORA, 1, timedelta(minutes=1)) is True


def test_peticiones_cortadas_por_limite_se_limpian(llave, db):
    limite.anotar("p:o:viejo", AHORA - timedelta(days=2))
    procesar(entrar("x@e.test", "0000"), AHORA, origen="10.0.0.1")
    assert not Intento.objects.filter(clave="p:o:viejo").exists()


# ---------------------------------------------------------------------------
# Auditoría
# ---------------------------------------------------------------------------

def test_auditoria_de_limite_no_guarda_pin_ni_codigo(activa):
    for i in range(10):
        procesar(entrar("victima.larga@e.test", "0000"), AHORA, origen=f"10.0.1.{i}")
    codigo = coordinacion.codigo_activacion(CORREO, AHORA)
    _veinte_fallos("10.0.0.1")
    r1 = procesar(entrar("victima.larga@e.test", "13579"), AHORA, origen="10.0.5.5")
    r2 = procesar(activar(CORREO, codigo, "24680"), AHORA, origen="10.0.0.1")
    assert r1 == OCUPADO and r2 == OCUPADO
    filas = list(Auditoria.objects.filter(accion="limite"))
    assert len(filas) == 2
    texto = " ".join(a.quien + " " + a.detalle for a in filas)
    for secreto in ("13579", "24680", codigo, LLAVE, "victima.larga@e.test"):
        assert secreto not in texto
    # la persona conocida sí queda como «quien» (como fallo y bloqueo); el correo desconocido no se escribe
    assert {a.quien for a in filas} == {"", CORREO}


# ---------------------------------------------------------------------------
# origen_de (foco 3: IP detrás de LiteSpeed)
# ---------------------------------------------------------------------------

def test_origen_toma_el_ultimo_valor_de_la_cabecera(rf, settings):
    settings.KAPTUS_IP_CABECERA = "HTTP_X_FORWARDED_FOR"
    assert origen_de(rf.post("/", HTTP_X_FORWARDED_FOR="1.1.1.1, 2.2.2.2")) == "2.2.2.2"
    assert origen_de(rf.post("/", HTTP_X_FORWARDED_FOR=" 3.3.3.3 ")) == "3.3.3.3"


def test_origen_sin_cabecera_configurada_usa_remote_addr(rf, settings):
    settings.KAPTUS_IP_CABECERA = ""
    assert origen_de(rf.post("/", HTTP_X_FORWARDED_FOR="9.9.9.9", REMOTE_ADDR="5.5.5.5")) == "5.5.5.5"


def test_origen_cae_a_remote_addr_si_falta_la_cabecera(rf, settings):
    settings.KAPTUS_IP_CABECERA = "HTTP_X_FORWARDED_FOR"
    assert origen_de(rf.post("/", REMOTE_ADDR="5.5.5.5")) == "5.5.5.5"
    assert origen_de(rf.post("/", HTTP_X_FORWARDED_FOR=" , ", REMOTE_ADDR="5.5.5.5")) == "5.5.5.5"


def test_la_vista_pasa_el_origen(client, llave, db, settings):
    settings.KAPTUS_IP_CABECERA = "HTTP_X_FORWARDED_FOR"
    for i in range(20):
        client.post("/", data=f'{{"llave":"{LLAVE}","accion":"entrar","correo":"x{i}@e.test","pin":"0000"}}',
                    content_type="text/plain", HTTP_X_FORWARDED_FOR="8.8.8.8, 10.1.1.1")
    r = client.post("/", data=f'{{"llave":"{LLAVE}","accion":"entrar","correo":"y@e.test","pin":"0000"}}',
                    content_type="text/plain", HTTP_X_FORWARDED_FOR="8.8.8.8, 10.1.1.1")
    assert r.json() == OCUPADO
    assert Intento.objects.filter(clave="f:o:10.1.1.1").count() == 20


# ---------------------------------------------------------------------------
# Permiso de la 0005 (lo usa la pantalla de coordinación, Tarea 4)
# ---------------------------------------------------------------------------

def test_persona_declara_el_permiso_administrar():
    """Aquí se fija la declaración; la fila de Permission (post_migrate de django.contrib.auth, Tarea 4) la prueba
    coordinacion/pruebas/test_cuentas.py::test_existe_el_permiso_tens_administrar_despues_de_migrar."""
    assert ("administrar", "Administrar dotación, códigos y configuración") in Persona._meta.permissions


# ---------------------------------------------------------------------------
# Ronda 1 de revisión
# ---------------------------------------------------------------------------

def test_ninguna_fila_de_intento_guarda_el_correo_en_claro(activa):
    for i in range(3):
        procesar(entrar(CORREO, "0000"), AHORA, origen=f"10.0.1.{i}")
        procesar(entrar("Desconocida@E.test", "0000"), AHORA, origen=f"10.0.1.{i}")
    claves = list(Intento.objects.values_list("clave", flat=True))
    assert claves.count(limite.clave_correo(CORREO)) == 3
    assert claves.count(limite.clave_correo("desconocida@e.test")) == 3
    for c in claves:
        assert "@" not in c and "tens1" not in c.lower() and "desconocida" not in c.lower()


def test_el_mismo_corte_se_audita_una_vez_por_minuto(activa):
    _veinte_fallos("10.0.0.1")
    for segundos in (0, 30, 60):  # dentro del minuto (ventana inclusiva): una sola fila
        assert procesar(entrar(CORREO), AHORA + timedelta(seconds=segundos), origen="10.0.0.1") == OCUPADO
    assert Auditoria.objects.filter(accion="limite").count() == 1
    despues = AHORA + timedelta(minutes=2)  # pasado el minuto desde la última marca: se vuelve a auditar
    assert procesar(entrar(CORREO), despues, origen="10.0.0.1") == OCUPADO
    assert Auditoria.objects.filter(accion="limite").count() == 2
    # otro origen cortado es otro corte: se audita aparte
    _veinte_fallos("10.0.0.2", despues)
    assert procesar(entrar(CORREO), despues, origen="10.0.0.2") == OCUPADO
    assert Auditoria.objects.filter(accion="limite").count() == 3


def test_intento_tiene_indice_compuesto_y_los_de_cada_campo():
    assert [i.fields for i in Intento._meta.indexes] == [["clave", "en"]]
    assert Intento._meta.get_field("clave").db_index and Intento._meta.get_field("en").db_index
