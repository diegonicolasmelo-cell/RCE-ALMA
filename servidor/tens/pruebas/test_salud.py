import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from django.core.exceptions import ImproperlyConfigured
from django.core.management import call_command, get_commands
from django.db import OperationalError, connection

from tens.formato import iso
from tens.models import Ajuste, Intento, Paciente, Registro
from tens.pruebas.fabrica import AHORA
from tens.pruebas.test_respaldo import sin_base_clinica

CAMPOS = {"ok", "base", "version", "censoEn", "respaldoEn", "respaldo", "servidorEn", "bitacora"}


@pytest.fixture(autouse=True)
def bitacora_aparte(monkeypatch):
    """Estas pruebas son de la base de TENS; el campo `bitacora` se prueba en rce/pruebas/test_bitacora_estado.py."""
    from rce.logica import bitacora_estado
    monkeypatch.setattr(bitacora_estado, "hay_base", lambda: False)


def test_salud_responde_campos_sin_datos_de_pacientes(client, censo_de_seis):
    r = client.get("/salud")
    assert r.status_code == 200
    d = r.json()
    assert set(d) == CAMPOS
    assert d["ok"] is True and d["base"] == "ok"
    assert d["censoEn"] == iso(AHORA)
    assert d["respaldoEn"] is None
    texto = r.content.decode()
    for pid in ("pid-01", "pid-06"):
        assert pid not in texto
    assert not re.search(r"\b(cama|ocupadas|pacientes|nombre|edad)\b", texto, re.IGNORECASE)


def test_salud_sin_censo_ni_respaldo(client, db):
    d = client.get("/salud").json()
    assert d["censoEn"] is None and d["respaldoEn"] is None
    assert d["ok"] is True


TENS_EN, CLINICA_EN = "2026-12-08T06:45:00.000Z", "2026-12-08T06:45:30.000Z"


def _respaldo(horas_despues=1, **props):
    """(respaldoEn, respaldo) de /salud `horas_despues` del respaldo de las 03:45, con esas propiedades."""
    from tens.servicio import config, salud

    for clave, valor in props.items():
        config.poner_prop(clave, valor)
    d = salud.estado(datetime(2026, 12, 8, 6, 45, tzinfo=timezone.utc) + timedelta(hours=horas_despues))
    assert d["ok"] is True  # un respaldo viejo no es una caída: el vigía solo mira `ok`
    return d["respaldoEn"], d["respaldo"]


def test_salud_sin_base_clinica_mira_solo_el_de_siempre(db, monkeypatch):
    sin_base_clinica(monkeypatch)
    assert _respaldo() == (None, "falta")
    assert _respaldo(RESPALDO_EN=TENS_EN) == (TENS_EN, "ok")
    assert _respaldo(horas_despues=27) == (TENS_EN, "viejo")


def test_salud_con_base_clinica_no_dice_ok_si_falta_el_suyo(db):
    assert _respaldo(RESPALDO_EN=TENS_EN) == (None, "falta")


def test_salud_con_base_clinica_muestra_el_mas_viejo_de_los_dos(db):
    assert _respaldo(RESPALDO_EN=TENS_EN, RESPALDO_RCE_EN=CLINICA_EN) == (TENS_EN, "ok")
    assert _respaldo(RESPALDO_RCE_EN="2026-12-06T06:45:00.000Z") == ("2026-12-06T06:45:00.000Z", "viejo")
    assert _respaldo(RESPALDO_RCE_EN=CLINICA_EN, RESPALDO_EN="2026-12-06T06:45:00.000Z") \
        == ("2026-12-06T06:45:00.000Z", "viejo")


@pytest.mark.parametrize("hora", ["", "ayer", "2026-12-08"])
def test_salud_con_una_hora_ilegible_dice_que_falta(db, hora):
    assert _respaldo(RESPALDO_EN=TENS_EN, RESPALDO_RCE_EN=hora) == (None, "falta")


def test_salud_version_desde_archivo(db, tmp_path, monkeypatch):
    from tens.servicio import salud

    monkeypatch.setattr(salud, "RUTA_VERSION", tmp_path / "VERSION")
    assert salud.estado(AHORA)["version"] == "desconocida"
    (tmp_path / "VERSION").write_text("abc1234\n")
    assert salud.estado(AHORA)["version"] == "abc1234"
    (tmp_path / "VERSION").write_text("  \n")
    assert salud.estado(AHORA)["version"] == "desconocida"
    (tmp_path / "VERSION").write_bytes(b"\xff\xfe\x00")
    assert salud.estado(AHORA)["version"] == "desconocida"


def test_salud_503_si_la_base_falla(client, db):
    from django.db.backends.utils import CursorWrapper

    def falla(self, *a, **k):
        raise OperationalError("base caída")

    with pytest.MonkeyPatch.context() as mp:  # se deshace antes del cierre de la transacción de la prueba
        mp.setattr(CursorWrapper, "execute", falla)
        r = client.get("/salud")
    assert r.status_code == 503
    d = r.json()
    assert d["ok"] is False and d["base"] == "falla"
    assert d["censoEn"] is None and d["respaldoEn"] is None
    assert set(d) == CAMPOS


def test_salud_503_con_interface_error(client, db):
    from django.db import InterfaceError
    from django.db.backends.utils import CursorWrapper

    def falla(self, *a, **k):
        raise InterfaceError("conexión cerrada")

    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(CursorWrapper, "execute", falla)
        r = client.get("/salud")
    assert r.status_code == 503 and r.json()["base"] == "falla"


def test_salud_por_https_con_debug_apagado(settings, client, db):
    settings.SECURE_SSL_REDIRECT = True
    r = client.get("/salud", secure=True)
    assert r.status_code == 200


def test_minuto_refresca_censo_de_ensayo(db, capsys):
    from tens.models import CensoEnsayo
    from tens.formato import leer_iso

    CensoEnsayo.objects.create(pid="pid-01", cama=1, ingreso=leer_iso("2026-12-01T10:00:00.000Z"), sexo="F",
                               edad=67)
    assert Paciente.objects.count() == 0
    call_command("kaptus_minuto")
    assert Paciente.objects.filter(ocupando=True).count() == 1
    assert Ajuste.objects.filter(clave="prop:CENSO_EN").exists()
    assert capsys.readouterr().out.strip().count("\n") == 0


def test_minuto_falla_con_codigo_si_el_origen_es_invalido(db, monkeypatch):
    from django.core.management.base import CommandError
    from tens.servicio import censo

    monkeypatch.setattr(censo, "filas_de_ensayo", lambda: "no es lista")
    with pytest.raises(CommandError):
        call_command("kaptus_minuto")


def test_noche_archiva_y_limpia_intentos_viejos(db, censo_de_seis, capsys):
    from django.contrib.sessions.backends.db import SessionStore
    from django.contrib.sessions.models import Session
    from django.utils import timezone

    Paciente.objects.filter(pid="pid-06").update(ocupando=False, visto_en=AHORA - timedelta(days=10))
    Registro.objects.create(id="r-vieja", pid="pid-06", cama=6, tipo="PERDIDA", hora_control=AHORA,
                            recibido_en=AHORA, cursor_en=AHORA)
    Intento.objects.create(clave="o:x", en=AHORA - timedelta(hours=30))
    Intento.objects.create(clave="o:y", en=AHORA - timedelta(hours=1))
    vencida = SessionStore()
    vencida["x"] = 1
    vencida.create()
    Session.objects.filter(session_key=vencida.session_key).update(expire_date=timezone.now() - timedelta(days=1))
    viva = SessionStore()
    viva["x"] = 1
    viva.create()
    from tens import reloj

    reloj.fijar(iso(AHORA))
    try:
        call_command("kaptus_noche")
    finally:
        reloj.fijar(None)
    assert Registro.objects.get(id="r-vieja").archivado_en is not None
    assert list(Intento.objects.values_list("clave", flat=True)) == ["o:y"]
    claves = set(Session.objects.values_list("session_key", flat=True))
    assert vencida.session_key not in claves and viva.session_key in claves
    assert capsys.readouterr().out.strip().count("\n") == 0


def test_noche_falla_con_codigo_si_archivar_no_puede(db, monkeypatch):
    from django.core.management.base import CommandError
    from tens.servicio import archivo

    monkeypatch.setattr(archivo, "archivar", lambda ahora: {"ok": False, "error": "OCUPADO_REINTENTAR"})
    with pytest.raises(CommandError):
        call_command("kaptus_noche")


def test_crontab_usa_los_comandos_que_existen():
    ruta = Path(__file__).resolve().parents[2] / "despliegue" / "crontab.txt"
    lineas = [l for l in ruta.read_text().splitlines() if l.strip() and not l.lstrip().startswith("#")]
    assert lineas
    comandos = set()
    for l in lineas:
        m = re.search(r"manage\.py (\w+)", l)
        assert m, l
        comandos.add(m.group(1))
        assert "cd ~/kaptus-app && ~/virtualenv/kaptus-app/3.13/bin/python manage.py" in l
        # Minuto: todo al log (un correo por minuto sería ruido). Noche y respaldo: solo stdout; stderr llega al
        # correo del cron.
        if "kaptus_minuto" in l:
            assert l.endswith(">> ~/kaptus-data/cron.log 2>&1")
        else:
            assert l.endswith(">> ~/kaptus-data/cron.log") and "2>" not in l
    assert comandos == {"kaptus_minuto", "kaptus_noche", "kaptus_respaldo"}
    assert comandos <= set(get_commands())
    assert lineas[0].startswith("* * * * * ") and lineas[1].startswith("20 3 * * * ")
    assert lineas[2].startswith("45 3 * * * ")


def test_sin_secretos_y_sin_debug_no_arranca(settings_sin_secretos):
    with pytest.raises(ImproperlyConfigured) as e:
        settings_sin_secretos()
    assert "SECRET_KEY" in str(e.value) or "KAPTUS_PIMIENTA" in str(e.value)


def test_pimienta_vacia_sin_debug_nombra_la_variable(settings_sin_secretos, monkeypatch):
    monkeypatch.setenv("SECRET_KEY", "ensayo")
    monkeypatch.setenv("KAPTUS_LLAVE_HASH", "ensayo")
    monkeypatch.setenv("KAPTUS_PIMIENTA", "")
    with pytest.raises(ImproperlyConfigured) as e:
        settings_sin_secretos()
    assert "KAPTUS_PIMIENTA" in str(e.value)


def test_sqlite_con_ruta_absoluta_conserva_la_barra(settings_sin_secretos, monkeypatch):
    monkeypatch.setenv("DEBUG", "true")
    monkeypatch.setenv("DATABASE_URL", "sqlite:////var/kaptus/db.sqlite3")
    m = settings_sin_secretos()
    assert str(m.DATABASES["default"]["NAME"]) == "/var/kaptus/db.sqlite3"


def test_sqlite_con_ruta_relativa(settings_sin_secretos, monkeypatch):
    monkeypatch.setenv("DEBUG", "true")
    monkeypatch.setenv("DATABASE_URL", "sqlite:///datos/db.sqlite3")
    m = settings_sin_secretos()
    assert str(m.DATABASES["default"]["NAME"]) == "datos/db.sqlite3"


def test_sin_allowed_hosts_y_sin_debug_no_arranca(settings_sin_secretos, monkeypatch):
    monkeypatch.setenv("SECRET_KEY", "ensayo")
    monkeypatch.setenv("KAPTUS_LLAVE_HASH", "ensayo")
    monkeypatch.setenv("KAPTUS_PIMIENTA", "ensayo")
    monkeypatch.delenv("ALLOWED_HOSTS", raising=False)
    with pytest.raises(ImproperlyConfigured) as e:
        settings_sin_secretos()
    assert "ALLOWED_HOSTS" in str(e.value)
