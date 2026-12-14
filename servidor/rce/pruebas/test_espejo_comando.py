"""`manage.py rce_espejo`: modos, códigos de salida y que nada de lo que imprime traiga datos. Datos inventados."""
import fcntl
import os
from io import StringIO

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError

from rce import inventados
from rce.enrutador import ALIAS
from rce.espejo import trabajador
from rce.logica import repo
from rce.models import DestinoEspejo, TareaEspejo, modelo
from rce.pruebas.conftest import con_base
from rce.pruebas.planilla_falsa import CENTINELA, ID_PLANILLA, TOKEN, PlanillaFalsa
from rce.pruebas.test_espejo import _encabezados, credencial, llave_pem  # noqa: F401 (fixtures)
from rce.traslado import planilla

NOMBRE = "Persona Muy Inventada"


@pytest.fixture
def entorno(monkeypatch, credencial, settings):  # noqa: F811
    settings.RCE_ESPEJO = True
    monkeypatch.setenv("RCE_ESPEJO_PLANILLA_ID", ID_PLANILLA)
    monkeypatch.setenv("RCE_ESPEJO_CREDENCIAL", str(credencial))
    monkeypatch.setenv("RCE_PLANILLA_ID", ID_PLANILLA)
    monkeypatch.setattr(planilla, "zonas_prohibidas", lambda: [])
    monkeypatch.setattr(planilla, "esperar", lambda s: None)

    def conectar(falsa):
        monkeypatch.setattr(planilla, "transporte_por_defecto", falsa)
        return falsa
    return conectar


def _correr(*args):
    """(salida, mensaje de error o None, código de salida)."""
    salida = StringIO()
    try:
        call_command("rce_espejo", *args, stdout=salida)
    except CommandError as error:
        return salida.getvalue(), str(error), error.returncode
    return salida.getvalue(), None, 0


@con_base
def test_apagado_no_llama_a_google(entorno, settings):
    falsa = entorno(PlanillaFalsa(_encabezados("CONFIG")))
    settings.RCE_ESPEJO = False
    assert _correr() == ("Espejo apagado (RCE_ESPEJO): no se hace nada.\n", None, 0)
    assert _correr("--estado")[2] == 2     # cola vacía con el espejo apagado: no prueba nada
    assert falsa.llamadas == []


@con_base
def test_copia_y_estado(entorno):
    falsa = entorno(PlanillaFalsa(_encabezados("IMPORTAR")))
    assert _correr() == ("", None, 0)      # sin nada que hacer no escribe en el log ni llama a Google
    assert falsa.llamadas == []
    repo.insertar("IMPORTAR", {"CAMA": "1", "NOMBRE": NOMBRE})
    salida, error, codigo = _correr("--estado")
    assert codigo == 1 and "Pendientes: 1 fila(s), 1 tarea(s)" in salida and "espera hace" in salida
    salida, error, codigo = _correr()
    assert codigo == 0 and "1 fila(s) al día, 0 en la cola" in salida
    assert falsa.fila("IMPORTAR", 2)[:2] == ["1", NOMBRE]
    salida, error, codigo = _correr("--estado")
    assert codigo == 0 and "Cola vacía." in salida


OTRA = "1CopiaDelEnsayoInventada-zyx987"


@con_base
def test_estado_dice_el_destino_sin_red_y_desconfia_si_no_es_la_real(entorno, monkeypatch):
    falsa = entorno(PlanillaFalsa(_encabezados("CONFIG")))
    salida, _, codigo = _correr("--estado")
    assert codigo == 0 and "Destino: …abcdef (la misma de RCE_PLANILLA_ID)" in salida and "ninguna todavía" in salida
    repo.insertar("CONFIG", {"CLAVE": "A"})
    assert "planilla «Planilla inventada» …abcdef (la misma de RCE_PLANILLA_ID)" in _correr()[0]
    llamadas = len(falsa.llamadas)
    salida, _, codigo = _correr("--estado")
    assert codigo == 0 and "confirmada: «Planilla inventada» …abcdef, hace" in salida
    with monkeypatch.context() as m:      # sigue apuntando a la copia del ensayo
        m.setenv("RCE_PLANILLA_ID", OTRA)
        salida, error, codigo = _correr("--estado")
        assert codigo == 3 and "NO es la de RCE_PLANILLA_ID" in salida and "Cola vacía." not in salida
        m.delenv("RCE_PLANILLA_ID")
        assert _correr("--estado")[2] == 3
    with monkeypatch.context() as m:      # cambió el destino después de escribir en otro
        m.setenv("RCE_PLANILLA_ID", OTRA)
        m.setenv("RCE_ESPEJO_PLANILLA_ID", OTRA)
        salida, error, codigo = _correr("--estado")
        assert codigo == 3 and "AVISO: el destino cambió" in salida
        assert "--descartar-ensayo" in _correr()[1]
    with monkeypatch.context() as m:
        m.delenv("RCE_ESPEJO_PLANILLA_ID")
        assert _correr("--estado")[2] == 3
    assert len(falsa.llamadas) == llamadas


@con_base
def test_la_fila_ilegible_se_ve_en_estado(entorno):
    entorno(PlanillaFalsa(_encabezados("IMPORTAR")))
    repo.insertar("IMPORTAR", {"CAMA": "1", "NOMBRE": NOMBRE})
    assert _correr()[2] == 0
    modelo("IMPORTAR").objects.using(ALIAS).update(NOMBRE="dañado")
    repo.borrar_filas("IMPORTAR", [2])
    salida, _, codigo = _correr("--estado")
    assert codigo == 1 and "IMPORTAR fila 2: PREVIA_ILEGIBLE" in salida and "Cola vacía" not in salida


@con_base
def test_descartar_la_cola_de_un_ensayo(entorno, settings, monkeypatch):
    entorno(PlanillaFalsa(_encabezados("CONFIG")))
    monkeypatch.setenv("RCE_PLANILLA_ID", OTRA)
    repo.insertar("CONFIG", {"CLAVE": "A"})

    def niega(fragmento, fin="abcdef"):
        _, error, codigo = _correr("--descartar-ensayo", fin)
        assert codigo == 1 and fragmento in error and TareaEspejo.objects.using(ALIAS).exists()
    niega("está encendido")
    settings.RCE_ESPEJO = False
    niega("nunca confirmó")
    settings.RCE_ESPEJO = True
    assert _correr()[2] == 0
    repo.insertar("CONFIG", {"CLAVE": "B"})
    settings.RCE_ESPEJO = False
    niega("la confirmación", "zyx987")
    with monkeypatch.context() as m:
        m.setenv("RCE_PLANILLA_ID", ID_PLANILLA)
        niega("es la planilla real")
        m.delenv("RCE_PLANILLA_ID")
        niega("faltan")
    with monkeypatch.context() as m:      # ya se puso la real: lo último escrito fue en la copia
        m.setenv("RCE_ESPEJO_PLANILLA_ID", "1TerceraInventada-qqq")
        niega("cambió")
    DestinoEspejo.objects.using(ALIAS).update(planilla_id=OTRA)
    niega("es la planilla real")          # la última escritura fue en la real
    DestinoEspejo.objects.using(ALIAS).update(planilla_id=ID_PLANILLA)
    salida, _, codigo = _correr("--descartar-ensayo", "abcdef")
    assert codigo == 0 and "1 tarea(s)" in salida and "traslado completo" in salida
    assert not TareaEspejo.objects.using(ALIAS).exists() and not DestinoEspejo.objects.using(ALIAS).exists()


@con_base
def test_comprobar_lista_las_filas_en_blanco_al_medio(entorno):
    """Diego las leería como un egreso sin datos: se quitan a mano, de abajo hacia arriba, al volver atrás."""
    falsa = entorno(PlanillaFalsa(_encabezados("ARCHIVO_PACIENTES", "MOVIL_USUARIOS"), filas_extra=9))
    for n in range(7):
        repo.insertar("ARCHIVO_PACIENTES", {"ID_ARCHIVO": f"a{n}"})
    assert _correr()[2] == 0
    repo.borrar_filas("ARCHIVO_PACIENTES", [3, 5, 8])      # la 8 es la última: no queda al medio
    assert _correr()[2] == 0
    nombres = falsa.filas["MOVIL_USUARIOS"][0]
    falsa.filas["MOVIL_USUARIOS"][1] = ["x" if n == "sal" else "" for n in nombres]
    salida, _, codigo = _correr("--comprobar")
    assert codigo == 0 and "Planilla: «Planilla inventada» …abcdef" in salida
    lineas = [linea.strip() for linea in salida.splitlines()]
    desde = lineas.index("Filas en blanco al medio: 3 (no son diferencias; de abajo hacia arriba)")
    assert lineas[desde + 1:desde + 4] == ["ARCHIVO_PACIENTES fila 5", "ARCHIVO_PACIENTES fila 3",
                                           "MOVIL_USUARIOS fila 2 (queda PIN)"]


@con_base
def test_comprobar_no_compara_columnas_que_el_esquema_no_conoce(entorno):
    falsa = entorno(PlanillaFalsa({"CONFIG": [["CLAVE", "VALOR", "Apuntes"]]}, filas_extra=3))
    repo.insertar("CONFIG", {"CLAVE": "A"})
    assert _correr()[2] == 0 and _correr("--comprobar")[2] == 0
    falsa.filas["CONFIG"][1] = ["A", "", "ojo"]
    assert _correr("--comprobar")[2] == 0


@con_base
def test_la_salida_no_trae_datos(entorno):
    hojas = _encabezados("IMPORTAR")
    falsa = entorno(PlanillaFalsa({"IMPORTAR": hojas["IMPORTAR"] + [["9", "Otra Persona Inventada"]]}))
    falsa.rechazar = lambda v: v == "malo"
    repo.insertar("IMPORTAR", {"CAMA": "1", "NOMBRE": NOMBRE})
    repo.insertar("IMPORTAR", {"CAMA": "malo", "NOMBRE": NOMBRE})
    todo = [_correr(), _correr("--estado"), _correr("--comprobar")]
    falsa.fallas = [("listar", 403)]
    todo.append(_correr("--ahora"))
    assert [t[2] for t in todo] == [1, 1, 1, 1]
    texto = repr(todo)
    assert "FILA_AJENA 1, RECHAZADA 1" in texto and "IMPORTAR fila 2" in texto and "columna NOMBRE: distinta" in texto
    for dato in ("Inventada", "malo", TOKEN, CENTINELA, ID_PLANILLA, "private_key"):
        assert dato not in texto


@con_base
def test_un_error_inesperado_sale_sin_su_mensaje(entorno, monkeypatch):
    entorno(PlanillaFalsa(_encabezados("CONFIG")))
    repo.insertar("CONFIG", {"CLAVE": "A"})

    def revienta(*a, **k):
        raise ValueError(NOMBRE)
    monkeypatch.setattr(trabajador, "_leer_base", revienta)
    _, error, codigo = _correr()
    assert codigo == 1 and "(ValueError)" in error and NOMBRE not in error


@con_base
def test_comprobar_usa_solo_lectura_y_da_igual_tras_copiar(entorno, cargada):
    falsa = entorno(PlanillaFalsa(inventados.generar()[0]))
    assert _correr("--comprobar")[2] == 0
    numero, celdas = repo.leer_con_fila("TIMELINE")[0]
    repo.escribir_fila("TIMELINE", numero, {**celdas, "TIPO": "otro"})
    salida, error, codigo = _correr("--comprobar")
    assert codigo == 1 and f"TIMELINE fila {numero} columna TIPO: distinta" in salida and "siguen en la cola" in salida
    assert set(falsa.alcances) == {"https://www.googleapis.com/auth/spreadsheets.readonly"}
    assert falsa.celdas_tocadas == set()
    assert _correr()[2] == 0 and _correr("--comprobar")[2] == 0


@con_base
def test_no_usa_las_variables_del_lector(entorno, monkeypatch, credencial):  # noqa: F811
    entorno(PlanillaFalsa(_encabezados("CONFIG")))
    monkeypatch.setenv("RCE_PLANILLA_ID", ID_PLANILLA)
    monkeypatch.setenv("RCE_PLANILLA_CREDENCIAL", str(credencial))
    for variable in ("RCE_ESPEJO_PLANILLA_ID", "RCE_ESPEJO_CREDENCIAL"):
        with monkeypatch.context() as m:
            m.delenv(variable)
            assert "RCE_ESPEJO_" in _correr()[1]
    os.chmod(credencial, 0o644)
    assert "chmod 600" in _correr()[1]


@con_base
def test_dos_corridas_no_se_montan(entorno, credencial):  # noqa: F811
    falsa = entorno(PlanillaFalsa(_encabezados("CONFIG")))
    repo.insertar("CONFIG", {"CLAVE": "A"})
    with open(credencial) as otra:
        fcntl.flock(otra, fcntl.LOCK_EX)
        salida, error, codigo = _correr()
        assert codigo == 0 and "Otra corrida" in salida and falsa.llamadas == []
    assert _correr()[2] == 0 and falsa.fila("CONFIG", 2)[0] == "A"


@con_base
def test_pisar_solo_una_fila_que_esta_con_error(entorno):
    falsa = entorno(PlanillaFalsa({"CONFIG": [["CLAVE", "VALOR"], ["AJENA"]]}))
    repo.insertar("CONFIG", {"CLAVE": "A"})
    assert "no hay nada que pisar" in _correr("--pisar", "CONFIG", "2")[1]
    assert "FILA_AJENA" in _correr()[1]
    assert "--pisar lleva" in _correr("--pisar", "NO_EXISTE", "2")[1]
    assert _correr("--pisar", "CONFIG", "2")[2] == 0
    assert falsa.fila("CONFIG", 2)[0] == "A"


@con_base
def test_el_traslado_se_niega_con_el_espejo_encendido_o_con_cola(entorno, settings, carpeta_inventada):
    with pytest.raises(CommandError, match="espejo"):
        call_command("rce_trasladar", str(carpeta_inventada))
    repo.insertar("CONFIG", {"CLAVE": "A"})
    settings.RCE_ESPEJO = False
    with pytest.raises(CommandError, match="espejo"):
        call_command("rce_trasladar", str(carpeta_inventada))
    _, error, codigo = _correr()
    assert codigo == 1 and "quedan filas" in error       # apagarlo con cola pendiente se nota en el log del cron
    TareaEspejo.objects.using(ALIAS).all().delete()
    with pytest.raises(CommandError, match="Django escribió .* CONFIG"):   # sin cola, la fila de Django igual se ve
        call_command("rce_trasladar", str(carpeta_inventada))
    repo.borrar("CONFIG", "CLAVE", "A")
    call_command("rce_trasladar", str(carpeta_inventada), stdout=StringIO())
