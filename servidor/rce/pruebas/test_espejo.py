"""El trabajador del espejo contra una planilla de Google en memoria (`planilla_falsa`). Datos inventados, sin red."""
import json
import os
from datetime import datetime, timedelta, timezone
from unittest import mock

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from rce import esquema, inventados
from rce.enrutador import ALIAS
from rce.espejo import google, trabajador
from rce.espejo.google import ClienteDeEdicion, Libro
from rce.logica import repo
from rce.models import DestinoEspejo, TareaEspejo, modelo
from rce.pruebas.conftest import con_base
from rce.pruebas.planilla_falsa import CENTINELA, ID_PLANILLA, PlanillaFalsa
from rce.traslado import bloqueo, carga, comprobaciones, planilla
from rce.traslado.filas import campos_de
from rce.traslado.lector import Exportacion, interpretar

AHORA = datetime(2026, 12, 12, 15, 0, tzinfo=timezone.utc)


@pytest.fixture(scope="module")
def llave_pem():
    llave = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    return llave.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                               serialization.NoEncryption()).decode()


@pytest.fixture
def credencial(tmp_path, llave_pem):
    ruta = tmp_path / "secretos" / "espejo.json"
    ruta.parent.mkdir()
    ruta.write_text(json.dumps({"type": "service_account", "client_email": "espejo@inventado.test",
                                "private_key": llave_pem}))
    os.chmod(ruta, 0o600)
    return ruta


@pytest.fixture(autouse=True)
def encendido(settings):
    settings.RCE_ESPEJO = True


def _encabezados(*hojas) -> dict:
    salida = {}
    for nombre in hojas:
        definicion = esquema.hoja(nombre)
        nombres = [c.nombre for c in definicion.columnas]
        salida[nombre] = [nombres] if definicion.filas_encabezado == 1 else \
            [[nombre], nombres] + [[] for _ in range(definicion.filas_encabezado - 2)]
    return salida


def _copiar(google_, credencial, ahora=AHORA, **opciones):
    datos = planilla.leer_credencial(credencial, [])
    return trabajador.copiar(Libro(ClienteDeEdicion(datos, google_, lambda s: None), ID_PLANILLA), ahora, **opciones)


def _cola() -> list:
    return sorted(set(TareaEspejo.objects.using(ALIAS).values_list("hoja", "fila", "error")))


# --- Ida y vuelta: lo escrito se lee igual que lo que escribe Diego --------------------------------------------------

def _exportar(google_, credencial, destino):
    planilla.exportar(destino, ID_PLANILLA, credencial, transporte=google_, espera=lambda s: None, prohibidas=[])
    return Exportacion(destino)


def _del_esquema(hoja, celdas) -> dict:
    """Como inserta Diego: lo que el esquema no conoce no se escribe."""
    return {c: v for c, v in celdas.items() if esquema.hoja(hoja).tiene(c)}


def _sin_diferencias(google_, credencial, destino):
    """La planilla que dejó el espejo, exportada y trasladada de nuevo: no cambia ni una fila de la base."""
    exportacion = _exportar(google_, credencial, destino)
    # La base tiene escrituras de Django: en producción el traslado se negaría (`bloqueo`). Aquí es la vara para comparar.
    with mock.patch.object(bloqueo, "motivo", lambda alias: None):
        resumen = carga.trasladar(exportacion, ALIAS)
    assert carga.sin_cambios(resumen), {h: r for h, r in resumen["hojas"].items()
                                        if r["creadas"] or r["cambiadas"] or r["borradas"]}
    informe = comprobaciones.comprobar(exportacion, ALIAS)
    assert informe.limpio, "\n".join(informe.lineas())


@con_base
def test_ida_y_vuelta_sobre_la_planilla_trasladada(cargada, credencial, tmp_path):
    """Todas las hojas: se reescribe, se borra al medio y se agrega al final; la base y la planilla quedan iguales."""
    hojas, _ = inventados.generar()
    falsa = PlanillaFalsa(hojas)
    for nombre, definicion in esquema.hojas().items():
        if nombre not in hojas:
            continue
        filas = repo.leer_con_fila(nombre)
        texto = next(c.nombre for c in definicion.columnas
                     if c.tipo == "texto" and not c.excluida and c.nombre != "ID_CAMA")
        for numero, celdas in filas[::2]:
            repo.escribir_fila(nombre, numero, {**celdas, texto: "=1+1 cambiado ñ 🫁"})
        if len(filas) > 4:
            repo.borrar_filas(nombre, [filas[2][0], filas[3][0]])
            repo.insertar(nombre, _del_esquema(nombre, filas[2][1]))
    for _ in range(20):
        resumen = _copiar(falsa, credencial)
        assert resumen.errores == {}
        if not resumen.quedan:
            break
    assert resumen.quedan == 0
    _sin_diferencias(falsa, credencial, tmp_path / "vuelta")


@con_base
def test_ida_y_vuelta_de_cada_tipo_de_celda_desde_hojas_vacias(credencial, tmp_path):
    """Las filas inventadas (con los casos raros: fuera de tipo, RUT como número, JSON con espacios…) insertadas por
    `repo` una a una."""
    origen, _ = inventados.generar()
    falsa = PlanillaFalsa({h: v[:esquema.hojas()[h].filas_encabezado] if h in esquema.hojas() else v
                           for h, v in origen.items()})
    total = 0
    for nombre in esquema.hojas():
        if nombre in origen:
            for _, celdas in interpretar(nombre, origen[nombre]).filas:
                repo.insertar(nombre, _del_esquema(nombre, celdas))
                total += 1
    for _ in range(20):
        resumen = _copiar(falsa, credencial)
        assert resumen.errores == {}
        if not resumen.quedan:
            break
    assert resumen.quedan == 0 and total > 200
    _sin_diferencias(falsa, credencial, tmp_path / "vuelta")


@con_base
def test_lo_que_parece_formula_numero_o_fecha_queda_como_texto(credencial):
    falsa = PlanillaFalsa(_encabezados("CONFIG"))
    textos = ["=1+1", "+56 9 0000 0000", "-5", "@algo", "007", "2026-12-01", "08:00", "TRUE", "'cita", "1e5", " x "]
    for n, texto in enumerate(textos):
        repo.insertar("CONFIG", {"CLAVE": f"C{n}", "VALOR": texto})
    assert _copiar(falsa, credencial).quedan == 0
    assert [f[1] for f in falsa.filas["CONFIG"][1:1 + len(textos)]] == textos


@con_base
def test_numeros_y_booleanos_conservan_su_tipo(credencial):
    falsa = PlanillaFalsa(_encabezados("CATALOGOS"))
    repo.insertar("CATALOGOS", {"TIPO": "T", "VALOR": "0", "ORDEN": 0, "ACTIVO": False})
    _copiar(falsa, credencial)
    fila = falsa.fila("CATALOGOS", 2)
    assert fila == ["T", "0", 0, False] and fila[3] is False and type(fila[2]) is int


# --- Repetir no duplica; borrar no corre filas -----------------------------------------------------------------------

@con_base
def test_borrar_deja_la_fila_en_blanco_sin_correr_las_demas(credencial):
    falsa = PlanillaFalsa(_encabezados("CONFIG"))
    filas = [repo.insertar("CONFIG", {"CLAVE": c, "VALOR": "1"}) for c in "ABC"]
    _copiar(falsa, credencial)
    repo.borrar_filas("CONFIG", [filas[1]])
    assert _copiar(falsa, credencial).quedan == 0
    assert falsa.fila("CONFIG", 2)[0] == "A" and falsa.fila("CONFIG", 4)[0] == "C"
    assert not any(falsa.fila("CONFIG", 3))


@con_base
def test_si_muere_despues_de_escribir_la_repeticion_no_duplica(credencial):
    falsa = PlanillaFalsa(_encabezados("CONFIG"))
    repo.insertar("CONFIG", {"CLAVE": "A", "VALOR": "1"})

    def caida():
        falsa.fallas = [("leer", "red")]
    falsa.despues_de_escribir = caida
    with pytest.raises(planilla.ErrorDePlanilla):
        _copiar(falsa, credencial)
    assert _cola() == [("CONFIG", 2, "")]          # no se confirmó: la tarea sigue
    falsa.despues_de_escribir = None
    escrituras = falsa.cuantas("escribir")
    assert _copiar(falsa, credencial).quedan == 0
    assert falsa.cuantas("escribir") == escrituras  # ya estaba igual: ni siquiera se reescribe
    assert [f for f in falsa.filas["CONFIG"] if any(f)] == [["CLAVE", "VALOR"], ["A", "1"]]


@con_base
@pytest.mark.parametrize("momento", ["leer", "escribir"])
def test_una_escritura_entremedio_no_se_pierde(credencial, momento):
    """Llega otra escritura cuando la fila ya se leyó de la base: lo viejo se copia, la tarea nueva sigue y la
    corrida siguiente deja lo nuevo."""
    falsa = PlanillaFalsa(_encabezados("CONFIG"))
    fila = repo.insertar("CONFIG", {"CLAVE": "A", "VALOR": "1"})
    falsa.antes_de[momento] = lambda: repo.escribir_fila("CONFIG", fila, {"CLAVE": "A", "VALOR": "2"})
    assert _copiar(falsa, credencial).quedan == 1
    assert falsa.fila("CONFIG", fila) == ["A", "1"]
    resumen = _copiar(falsa, credencial)
    assert resumen.quedan == 0 and resumen.errores == {}
    assert falsa.fila("CONFIG", fila) == ["A", "2"]


@con_base
def test_muere_entre_dos_versiones_y_la_fila_sigue_siendo_propia(credencial):
    """Se escribió v1, murió antes de borrar la tarea y llegó v2: la planilla con v1 se reconoce como propia."""
    falsa = PlanillaFalsa(_encabezados("CONFIG"))
    fila = repo.insertar("CONFIG", {"CLAVE": "A", "VALOR": "1"})
    falsa.despues_de_escribir = lambda: falsa.fallas.append(("leer", "red"))
    with pytest.raises(planilla.ErrorDePlanilla):
        _copiar(falsa, credencial)
    falsa.despues_de_escribir = None
    repo.escribir_fila("CONFIG", fila, {"CLAVE": "A", "VALOR": "2"})
    resumen = _copiar(falsa, credencial)
    assert resumen.errores == {} and resumen.quedan == 0 and falsa.fila("CONFIG", fila) == ["A", "2"]


@con_base
def test_numero_reutilizado_tras_borrar_la_ultima(credencial):
    falsa = PlanillaFalsa(_encabezados("CONFIG"))
    fila = repo.insertar("CONFIG", {"CLAVE": "A", "VALOR": "1"})
    _copiar(falsa, credencial)
    repo.borrar_filas("CONFIG", [fila])
    assert repo.insertar("CONFIG", {"CLAVE": "B"}) == fila
    assert _copiar(falsa, credencial).errores == {}
    assert falsa.fila("CONFIG", fila) == ["B", ""]


# --- Guardas ---------------------------------------------------------------------------------------------------------

@con_base
def test_no_escribe_encima_de_otro_registro(credencial):
    falsa = PlanillaFalsa({"CONFIG": [["CLAVE", "VALOR"], ["AJENA", "x"]]})
    fila = repo.insertar("CONFIG", {"CLAVE": "A", "VALOR": "1"})
    otra = repo.insertar("CONFIG", {"CLAVE": "B", "VALOR": "2"})
    resumen = _copiar(falsa, credencial)
    assert resumen.errores == {("CONFIG", fila): trabajador.FILA_AJENA} and resumen.quedan == 1
    assert falsa.fila("CONFIG", fila) == ["AJENA", "x"] and falsa.fila("CONFIG", otra) == ["B", "2"]
    # Espera su turno; una persona decide pisarla, y solo esa.
    assert _copiar(falsa, credencial).errores == {}
    resumen = _copiar(falsa, credencial, pisar=("CONFIG", fila))
    assert resumen.quedan == 0 and falsa.fila("CONFIG", fila) == ["A", "1"]


@con_base
def test_una_planilla_corrida_se_detecta(cargada, credencial):
    """Alguien eliminó una fila a mano: todas las de abajo son de otro registro y ninguna se toca."""
    hojas, _ = inventados.generar()
    falsa = PlanillaFalsa(hojas)
    filas = repo.leer_con_fila("TIMELINE")
    del falsa.filas["TIMELINE"][1]
    antes = [list(f) for f in falsa.filas["TIMELINE"]]
    for numero, celdas in filas[2:4]:
        repo.escribir_fila("TIMELINE", numero, {**celdas, "TIPO": "cambiado"})
    assert set(_copiar(falsa, credencial).errores.values()) == {trabajador.FILA_AJENA}
    assert falsa.filas["TIMELINE"] == antes


@con_base
@pytest.mark.parametrize("danar", [
    lambda n: n[1:], lambda n: [n[1], n[0]] + n[2:], lambda n: ["", *n[1:]], lambda n: [], lambda n: n + [n[0]],
])
def test_se_niega_si_el_encabezado_no_es_el_del_esquema(credencial, danar):
    hojas = _encabezados("CONFIG", "CATALOGOS")
    hojas["CATALOGOS"] = [danar(hojas["CATALOGOS"][0])]
    falsa = PlanillaFalsa(hojas)
    repo.insertar("CATALOGOS", {"TIPO": "T"})
    repo.insertar("CONFIG", {"CLAVE": "A"})
    resumen = _copiar(falsa, credencial)
    assert resumen.errores == {("CATALOGOS", 2): trabajador.ENCABEZADO} and resumen.copiadas == 1
    assert not {h for h, *_ in falsa.celdas_tocadas} - {"CONFIG"}


@con_base
def test_hoja_que_no_esta_en_la_planilla(credencial):
    falsa = PlanillaFalsa(_encabezados("CONFIG"))
    repo.insertar("CATALOGOS", {"TIPO": "T"})
    assert _copiar(falsa, credencial).errores == {("CATALOGOS", 2): trabajador.HOJA_NO_EXISTE}


@con_base
def test_las_columnas_de_pin_no_se_tocan_ni_se_vacian(credencial):
    hojas = _encabezados("MOVIL_USUARIOS")
    nombres = hojas["MOVIL_USUARIOS"][0]
    persona = {"correo": "uno@inventado.test", "nombre": "Uno Inventado"}
    hojas["MOVIL_USUARIOS"].append([{**persona, "sal": "SAL", "hashPin": "HASH"}.get(n, "") for n in nombres])
    falsa = PlanillaFalsa(hojas)
    modelo("MOVIL_USUARIOS").objects.using(ALIAS).create(
        fila=2, **campos_de(esquema.hoja("MOVIL_USUARIOS"), persona))
    repo.escribir_fila("MOVIL_USUARIOS", 2, {**persona, "rol": "SUPERVISION"})
    assert _copiar(falsa, credencial).errores == {}
    fila = dict(zip(nombres, falsa.fila("MOVIL_USUARIOS", 2)))
    assert (fila["sal"], fila["hashPin"], fila["rol"]) == ("SAL", "HASH", "SUPERVISION")
    pines = {nombres.index("sal"), nombres.index("hashPin")}
    assert not pines & {c for _, _, c in falsa.celdas_tocadas}
    # Borrada la persona y reutilizada su fila, la nueva heredaría ese PIN: no se escribe. Ni siquiera pisando.
    repo.borrar_filas("MOVIL_USUARIOS", [2])
    repo.insertar("MOVIL_USUARIOS", {"correo": "dos@inventado.test"})
    assert _copiar(falsa, credencial).errores == {("MOVIL_USUARIOS", 2): trabajador.PIN_AJENO}
    assert _copiar(falsa, credencial, pisar=("MOVIL_USUARIOS", 2)).errores == {("MOVIL_USUARIOS", 2): trabajador.PIN_AJENO}


@con_base
def test_dato_sin_columna_en_la_planilla_no_se_pierde_en_silencio(credencial):
    hojas = _encabezados("SUGERENCIAS")
    ultima = hojas["SUGERENCIAS"][0].pop()
    falsa = PlanillaFalsa(hojas)
    repo.insertar("SUGERENCIAS", {"ID": "s1"})
    repo.insertar("SUGERENCIAS", {"ID": "s2", ultima: "x"})
    assert _copiar(falsa, credencial).errores == {("SUGERENCIAS", 3): trabajador.COLUMNA_SIN_LUGAR}
    assert falsa.fila("SUGERENCIAS", 2)[0] == "s1"


@con_base
def test_dato_en_columna_sin_nombre(credencial):
    falsa = PlanillaFalsa({"CONFIG": [["CLAVE", "VALOR"], ["", "", "suelto"]]})
    repo.insertar("CONFIG", {"CLAVE": "A"})
    assert _copiar(falsa, credencial).errores == {("CONFIG", 2): trabajador.DATO_SIN_ENCABEZADO}


@con_base
def test_reconoce_una_celda_con_formato_de_fecha(credencial):
    """Una fecha que Google guarda como número de serie llega a la base como AAAA-MM-DD: la fila sigue siendo propia."""
    falsa = PlanillaFalsa({"CONFIG": [["CLAVE", "VALOR"], ["A", 46357]]})
    falsa.fechas[("CONFIG", 2, 1)] = "01/12/2026"
    iso = planilla._fecha_de_serie("CONFIG", 2, 2, 46357)
    modelo("CONFIG").objects.using(ALIAS).create(fila=2, **campos_de(esquema.hoja("CONFIG"), {"CLAVE": "A", "VALOR": iso}))
    repo.escribir_fila("CONFIG", 2, {"CLAVE": "B", "VALOR": iso})
    assert _copiar(falsa, credencial).errores == {}
    assert falsa.fila("CONFIG", 2) == ["B", iso]


@con_base
def test_un_numero_en_una_celda_con_formato_de_fecha_se_nombra(credencial):
    """Google conserva el formato: el número se lee de vuelta como fecha (y Diego también lo leería así)."""
    falsa = PlanillaFalsa(_encabezados("CATALOGOS"), filas_extra=2)
    falsa.fechas[("CATALOGOS", 2, 2)] = "01/12/2026"
    repo.insertar("CATALOGOS", {"TIPO": "T", "ORDEN": 46357})
    for _ in range(2):
        assert _copiar(falsa, credencial, todas=True).errores == {("CATALOGOS", 2): trabajador.FORMATO_FECHA}
    falsa.fechas.clear()      # una persona le quita el formato
    assert _copiar(falsa, credencial, todas=True).quedan == 0
    assert falsa.fila("CATALOGOS", 2)[2] == 46357


# --- Columnas que el esquema no conoce -------------------------------------------------------------------------------

def _con_apunte(filas):
    return PlanillaFalsa({"CONFIG": [["CLAVE", "VALOR", "Apuntes"], *filas]})


def _trasladada(celdas, fila=2):
    modelo("CONFIG").objects.using(ALIAS).create(fila=fila, **campos_de(esquema.hoja("CONFIG"), celdas))


@con_base
def test_no_toca_una_columna_que_el_esquema_no_conoce(credencial):
    falsa = _con_apunte([["A", "1", "ojo"]])
    _trasladada({"CLAVE": "A", "VALOR": "1", "Apuntes": "ojo"})
    repo.upsert("CONFIG", "CLAVE", {"CLAVE": "A", "VALOR": "2"})
    assert _copiar(falsa, credencial).errores == {}
    assert falsa.fila("CONFIG", 2) == ["A", "2", "ojo"] and ("CONFIG", 2, 2) not in falsa.celdas_tocadas
    falsa.filas["CONFIG"][1][2] = "otro apunte"      # cambiarlo a mano no vuelve ajena la fila
    repo.upsert("CONFIG", "CLAVE", {"CLAVE": "A", "VALOR": "3"})
    assert _copiar(falsa, credencial).errores == {}
    assert falsa.fila("CONFIG", 2) == ["A", "3", "otro apunte"]


@con_base
@pytest.mark.parametrize("copiar_entremedio", [True, False])
def test_al_borrar_la_fila_se_va_su_apunte(credencial, copiar_entremedio):
    """Como el deleteRow de Diego. Si quedara, se pegaría al registro que reutilice ese número."""
    falsa = _con_apunte([["A", "1", "ojo"]])
    _trasladada({"CLAVE": "A", "VALOR": "1", "Apuntes": "ojo"})
    repo.borrar_filas("CONFIG", [2])
    if copiar_entremedio:
        assert _copiar(falsa, credencial).errores == {} and not any(falsa.fila("CONFIG", 2))
    assert repo.insertar("CONFIG", {"CLAVE": "B"}) == 2
    assert _copiar(falsa, credencial).errores == {}
    assert falsa.fila("CONFIG", 2) == ["B", "", ""]


@con_base
def test_no_inserta_en_una_fila_que_solo_tiene_un_apunte(credencial):
    falsa = _con_apunte([["", "", "suelto"]])
    repo.insertar("CONFIG", {"CLAVE": "A"})
    assert _copiar(falsa, credencial).errores == {("CONFIG", 2): trabajador.FILA_AJENA}
    assert falsa.fila("CONFIG", 2) == ["", "", "suelto"]


# --- Filas físicas ---------------------------------------------------------------------------------------------------

@con_base
def test_agrega_filas_fisicas_con_el_formato_de_la_anterior(credencial):
    falsa = PlanillaFalsa(_encabezados("CONFIG"), filas_extra=1)
    for n in range(4):
        repo.insertar("CONFIG", {"CLAVE": f"C{n}"})
    assert _copiar(falsa, credencial).quedan == 0
    assert len(falsa.filas["CONFIG"]) == 2 + google.FILAS_NUEVAS and set(falsa.formato["CONFIG"]) == {"texto"}


# --- Errores: ninguno pierde tareas ----------------------------------------------------------------------------------

@con_base
def test_una_fila_que_google_rechaza_no_frena_a_las_demas(credencial):
    falsa = PlanillaFalsa(_encabezados("CONFIG"))
    for n in range(9):
        repo.insertar("CONFIG", {"CLAVE": f"C{n}", "VALOR": "L" * 50_001 if n == 4 else "ok"})
    resumen = _copiar(falsa, credencial)
    assert resumen.errores == {("CONFIG", 6): trabajador.RECHAZADA} and resumen.copiadas == 8
    assert _cola() == [("CONFIG", 6, "RECHAZADA")]
    assert [falsa.fila("CONFIG", n)[0] if falsa.fila("CONFIG", n) else "" for n in range(2, 11)] == \
        ["C0", "C1", "C2", "C3", "", "C5", "C6", "C7", "C8"]
    # Corregida en Django, entra en su lugar.
    repo.escribir_fila("CONFIG", 6, {"CLAVE": "C4", "VALOR": "corto"})
    assert _copiar(falsa, credencial, todas=True).quedan == 0 and falsa.fila("CONFIG", 6) == ["C4", "corto"]


@con_base
@pytest.mark.parametrize("falla", [("leer", 403), ("escribir", 403), ("escribir", "red"), ("listar", 404),
                                   ("token", 401)])
def test_un_error_general_no_culpa_a_ninguna_fila(credencial, falla):
    falsa = PlanillaFalsa(_encabezados("CONFIG"))
    repo.insertar("CONFIG", {"CLAVE": "A"})
    falsa.fallas = [falla]
    with pytest.raises(planilla.ErrorDePlanilla) as error:
        _copiar(falsa, credencial)
    assert CENTINELA not in str(error.value)
    assert _cola() == [("CONFIG", 2, "")]
    assert _copiar(falsa, credencial).quedan == 0


@con_base
def test_429_y_5xx_se_reintentan(credencial):
    falsa = PlanillaFalsa(_encabezados("CONFIG"))
    repo.insertar("CONFIG", {"CLAVE": "A"})
    falsa.fallas = [("escribir", 429), ("escribir", 503)]
    assert _copiar(falsa, credencial).quedan == 0 and falsa.cuantas("escribir") == 3


@con_base
def test_respeta_el_tope_de_peticiones_y_la_corrida_siguiente_sigue(credencial, monkeypatch):
    monkeypatch.setattr(trabajador, "FILAS_POR_TANDA", 2)
    monkeypatch.setattr(google, "TOPE_PETICIONES", 11)   # 1 de hojas + 5 por tanda
    falsa = PlanillaFalsa(_encabezados("CONFIG"))
    for n in range(6):
        repo.insertar("CONFIG", {"CLAVE": f"C{n}"})
    resumen = _copiar(falsa, credencial)
    assert resumen.copiadas == 4 and resumen.quedan == 2 and resumen.errores == {}
    assert len([t for t in falsa.llamadas if t != "token"]) <= 11
    assert [falsa.fila("CONFIG", n)[0] for n in range(2, 6)] == ["C0", "C1", "C2", "C3"]   # la más vieja primero
    assert _copiar(falsa, credencial).quedan == 0


@con_base
def test_un_lote_muy_pesado_se_parte(credencial, monkeypatch):
    monkeypatch.setattr(trabajador, "BYTES_POR_ENVIO", 900)
    falsa = PlanillaFalsa(_encabezados("CONFIG"))
    for n in range(4):
        repo.insertar("CONFIG", {"CLAVE": f"C{n}", "VALOR": "x" * 300})
    assert _copiar(falsa, credencial).quedan == 0 and falsa.cuantas("escribir") > 1


@con_base
def test_si_google_guarda_otra_cosa_la_tarea_no_se_da_por_hecha(credencial):
    falsa = PlanillaFalsa(_encabezados("CONFIG"))
    falsa.alterar = lambda v: v.upper() if isinstance(v, str) else v
    repo.insertar("CONFIG", {"CLAVE": "a"})
    for _ in range(2):
        assert _copiar(falsa, credencial, todas=True).errores == {("CONFIG", 2): trabajador.NO_QUEDO_IGUAL}
    assert _cola() == [("CONFIG", 2, "NO_QUEDO_IGUAL")]


@con_base
def test_la_fila_que_falla_espera_cada_vez_mas(credencial):
    falsa = PlanillaFalsa({"CONFIG": [["OTRA"]]})
    repo.insertar("CONFIG", {"CLAVE": "A"})
    assert _copiar(falsa, credencial).errores
    assert not _copiar(falsa, credencial, AHORA + timedelta(minutes=1)).errores      # todavía no le toca
    assert _copiar(falsa, credencial, AHORA + timedelta(minutes=3)).errores
    assert not _copiar(falsa, credencial, AHORA + timedelta(minutes=6)).errores
    assert TareaEspejo.objects.using(ALIAS).get().intentos == 2


@con_base
def test_una_fila_que_la_base_no_puede_abrir_no_frena_a_las_demas(credencial):
    falsa = PlanillaFalsa(_encabezados("IMPORTAR"))
    for n in "AB":
        repo.insertar("IMPORTAR", {"CAMA": n, "NOMBRE": "Nombre Inventado"})
    modelo("IMPORTAR").objects.using(ALIAS).filter(fila=2).update(NOMBRE="dañado")
    assert _copiar(falsa, credencial).errores == {("IMPORTAR", 2): trabajador.BASE_ILEGIBLE}
    assert falsa.fila("IMPORTAR", 3)[0] == "B"


@con_base
@pytest.mark.parametrize("borrar", [True, False])
def test_fila_anterior_ilegible_espera_a_una_persona(credencial, borrar):
    falsa = PlanillaFalsa(_encabezados("IMPORTAR"))
    repo.insertar("IMPORTAR", {"CAMA": "A", "NOMBRE": "Nombre Inventado"})
    _copiar(falsa, credencial)
    modelo("IMPORTAR").objects.using(ALIAS).filter(fila=2).update(NOMBRE="dañado")
    repo.borrar_filas("IMPORTAR", [2]) if borrar else repo.escribir_fila("IMPORTAR", 2, {"CAMA": "B"})
    assert _copiar(falsa, credencial).errores == {("IMPORTAR", 2): trabajador.PREVIA_ILEGIBLE}
    assert falsa.fila("IMPORTAR", 2)[0] == "A"
    assert _copiar(falsa, credencial, pisar=("IMPORTAR", 2)).quedan == 0
    assert falsa.fila("IMPORTAR", 2)[0] == ("" if borrar else "B")


@con_base
def test_la_correccion_de_una_fila_rechazada_no_hereda_la_espera(credencial):
    falsa = PlanillaFalsa(_encabezados("CONFIG"))
    falsa.rechazar = lambda v: v == "malo"
    repo.insertar("CONFIG", {"CLAVE": "A", "VALOR": "malo"})
    for minuto in (0, 5, 15, 40):
        assert _copiar(falsa, credencial, AHORA + timedelta(minutes=minuto)).errores
    repo.escribir_fila("CONFIG", 2, {"CLAVE": "A", "VALOR": "bueno"})
    assert _copiar(falsa, credencial, AHORA + timedelta(minutes=41)).quedan == 0


@con_base
def test_la_correccion_que_llega_durante_el_rechazo_tampoco(credencial):
    falsa = PlanillaFalsa(_encabezados("CONFIG"))
    falsa.rechazar = lambda v: v == "malo"
    repo.insertar("CONFIG", {"CLAVE": "A", "VALOR": "malo"})
    falsa.antes_de["escribir"] = lambda: repo.escribir_fila("CONFIG", 2, {"CLAVE": "A", "VALOR": "bueno"})
    assert _copiar(falsa, credencial).errores
    assert _copiar(falsa, credencial, AHORA + timedelta(seconds=5)).quedan == 0


# --- Destino ---------------------------------------------------------------------------------------------------------

@con_base
def test_anota_el_destino_y_se_niega_a_seguir_en_otra_planilla(credencial):
    falsa = PlanillaFalsa(_encabezados("CONFIG"))
    repo.insertar("CONFIG", {"CLAVE": "A"})
    _copiar(falsa, credencial)
    ultimo = DestinoEspejo.objects.using(ALIAS).get()
    assert (ultimo.planilla_id, ultimo.titulo) == (ID_PLANILLA, "Planilla inventada")
    DestinoEspejo.objects.using(ALIAS).update(planilla_id="1OtraPlanillaInventada")
    repo.insertar("CONFIG", {"CLAVE": "B"})
    llamadas = len(falsa.llamadas)
    with pytest.raises(planilla.ErrorDePlanilla, match="otra planilla"):
        _copiar(falsa, credencial)
    assert len(falsa.llamadas) == llamadas and _cola() == [("CONFIG", 3, "")]


# --- Permisos --------------------------------------------------------------------------------------------------------

@con_base
def test_solo_el_espejo_pide_edicion(credencial, tmp_path):
    falsa = PlanillaFalsa(_encabezados("CONFIG"))
    repo.insertar("CONFIG", {"CLAVE": "A"})
    _copiar(falsa, credencial)
    _exportar(falsa, credencial, tmp_path / "e")
    assert falsa.alcances == ["https://www.googleapis.com/auth/spreadsheets",
                              "https://www.googleapis.com/auth/spreadsheets.readonly"]
