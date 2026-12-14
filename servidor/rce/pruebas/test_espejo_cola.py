"""La cola del espejo: qué deja `repo` en ella, en qué transacción, y que nadie más escriba hojas. Datos inventados."""
import ast
from pathlib import Path

import pytest
from django.conf import settings as ajustes
from django.db import DatabaseError, transaction

from rce import esquema, models
from rce.enrutador import ALIAS
from rce.espejo import cola
from rce.logica import repo
from rce.models import TareaEspejo, modelo
from rce.pruebas.conftest import con_base
from rce.traslado import carga

FILA = {"ID_CAMA": "UCI-01", "NOMBRE": "Paciente Inventado", "RUT": "99.990.001-K"}


def _tareas():
    return list(TareaEspejo.objects.using(ALIAS).values_list("hoja", "fila", "operacion"))


@pytest.fixture
def encendido(settings):
    settings.RCE_ESPEJO = True


def test_nace_apagado():
    assert ajustes.RCE_ESPEJO is False and cola.encendido() is False


@con_base
def test_apagado_no_deja_tareas():
    fila = repo.insertar("CAMAS_ESTADO", FILA)
    repo.escribir_fila("CAMAS_ESTADO", fila, {**FILA, "EDAD": 70})
    repo.borrar_filas("CAMAS_ESTADO", [fila])
    assert _tareas() == []


@con_base
def test_cada_escritura_deja_su_tarea_con_la_huella_previa(encendido):
    fila = repo.insertar("CAMAS_ESTADO", FILA)
    repo.actualizar("CAMAS_ESTADO", "ID_CAMA", "UCI-01", {"EDAD": 70})
    repo.upsert("CAMAS_ESTADO", "ID_CAMA", FILA)
    repo.borrar("CAMAS_ESTADO", "ID_CAMA", "UCI-01")
    assert _tareas() == [("CAMAS_ESTADO", fila, op) for op in ("insertar", "escribir", "escribir", "borrar")]
    previas = list(TareaEspejo.objects.using(ALIAS).values_list("huella_previa", flat=True))
    assert previas == ["", *(cola.huella("CAMAS_ESTADO", c) for c in (FILA, {**FILA, "EDAD": 70}, FILA))]


@con_base
def test_borrar_varias_deja_una_tarea_por_fila_que_existia(encendido):
    filas = [repo.insertar("CONFIG", {"CLAVE": f"C{n}"}) for n in range(3)]
    TareaEspejo.objects.using(ALIAS).all().delete()
    assert repo.borrar_filas("CONFIG", filas[:2] + [999]) == 2
    assert _tareas() == [("CONFIG", f, "borrar") for f in filas[:2]]


@con_base
def test_la_tarea_no_lleva_datos_clinicos(encendido):
    repo.insertar("CAMAS_ESTADO", FILA)
    repo.actualizar("CAMAS_ESTADO", "ID_CAMA", "UCI-01", {"NOMBRE": "Otra Inventada"})
    for tarea in TareaEspejo.objects.using(ALIAS).values():
        texto = repr(tarea)
        assert not any(dato in texto for dato in ("Inventad", "99.990", "99990001", "UCI-01"))


@con_base
def test_con_el_espejo_encendido_no_se_traslada_lo_llame_quien_lo_llame(encendido, exportacion):
    with pytest.raises(carga.ErrorDeTraslado, match="espejo"):
        carga.trasladar(exportacion, ALIAS)
    assert _tareas() == [] and repo.leer("TIMELINE") == []


@con_base
def test_escribir_una_fila_que_no_existe_falla_igual_y_no_encola(encendido):
    with pytest.raises(DatabaseError), transaction.atomic(using=ALIAS):
        repo.escribir_fila("CONFIG", 50, {"CLAVE": "X"})
    assert _tareas() == []


@pytest.mark.django_db(databases=["default", ALIAS], transaction=True)
def test_fuera_de_una_transaccion_la_fila_y_su_tarea_van_juntas(encendido, monkeypatch):
    """`repo` se usa también sin transacción de quien llama: si la tarea no queda, la escritura se deshace."""
    with pytest.raises(RuntimeError):
        cola.encolar("CONFIG", {2: ""}, cola.INSERTAR)
    fila = repo.insertar("CONFIG", {"CLAVE": "A", "VALOR": "1"})
    antes = _tareas()

    def falla(*a, **k):
        raise RuntimeError("cola caída")
    monkeypatch.setattr(cola, "encolar", falla)
    for escribir in (lambda: repo.insertar("CONFIG", {"CLAVE": "B"}),
                     lambda: repo.escribir_fila("CONFIG", fila, {"CLAVE": "A", "VALOR": "2"}),
                     lambda: repo.borrar_filas("CONFIG", [fila])):
        with pytest.raises(RuntimeError):
            escribir()
        assert repo.leer("CONFIG") == [{"CLAVE": "A", "VALOR": "1"}] and _tareas() == antes


@con_base
def test_si_quien_llama_deshace_la_tarea_se_va(encendido):
    with pytest.raises(ZeroDivisionError), transaction.atomic(using=ALIAS):
        repo.insertar("CONFIG", {"CLAVE": "A"})
        1 / 0
    assert _tareas() == [] and repo.leer("CONFIG") == []


@con_base
def test_una_fila_indescifrable_se_reescribe_y_se_borra_igual_que_apagado(encendido):
    """El espejo no frena una escritura clínica: la tarea nace marcada para que alguien la vea."""
    fila = repo.insertar("CAMAS_ESTADO", FILA)
    modelo("CAMAS_ESTADO").objects.using(ALIAS).filter(fila=fila).update(NOMBRE="dañado")
    repo.escribir_fila("CAMAS_ESTADO", fila, {**FILA, "EDAD": 71})
    assert repo.leer("CAMAS_ESTADO") == [{**FILA, "EDAD": 71}]
    modelo("CAMAS_ESTADO").objects.using(ALIAS).filter(fila=fila).update(NOMBRE="dañado")
    assert repo.borrar_filas("CAMAS_ESTADO", [fila]) == 1
    marcas = list(TareaEspejo.objects.using(ALIAS).values_list("operacion", "error"))
    assert marcas == [("insertar", ""), ("escribir", "PREVIA_ILEGIBLE"), ("borrar", "PREVIA_ILEGIBLE")]


# --- Vigilancia: las hojas se escriben solo en repo.py ---------------------------------------------------------------

RAIZ = Path(ajustes.BASE_DIR)
# Quién puede tocar los modelos de las hojas, y por qué. Un archivo nuevo aquí escribe (o podría escribir) sin encolar:
# si escribe, tiene que pasar por repo.py; si solo lee, se agrega.
PERMITIDOS = {
    "rce/models.py": "los define",
    "rce/logica/repo.py": "el único que escribe, y encola",
    "rce/logica/plantillas.py": "solo cuenta filas",
    "rce/traslado/carga.py": "el traslado: la planilla es la fuente, no encola",
    "rce/traslado/bloqueo.py": "solo lee",
    "rce/traslado/comprobaciones.py": "solo lee",
    "rce/espejo/trabajador.py": "solo lee",
}
SQL_CRUDO = {"rce/logica/bitacora_estado.py",   # la espera de la sesión en MariaDB, como candado.py
             "rce/logica/candado.py", "rce/traslado/ensayo.py", "tens/servicio/salud.py"}


def _fuentes():
    for ruta in sorted(RAIZ.rglob("*.py")):
        relativa = ruta.relative_to(RAIZ)
        if not {"pruebas", "migrations", ".venv"} & set(relativa.parts):
            yield relativa.as_posix(), ast.parse(ruta.read_text(encoding="utf-8"))


def _nombres(arbol) -> set:
    nombres = set()
    for nodo in ast.walk(arbol):
        if isinstance(nodo, ast.ImportFrom):
            nombres |= {a.name for a in nodo.names}
        elif isinstance(nodo, ast.Attribute):
            nombres.add(nodo.attr)
        elif isinstance(nodo, ast.Name):
            nombres.add(nodo.id)
    return nombres


def test_nadie_mas_toca_los_modelos_de_las_hojas():
    de_hojas = {h.clase for h in esquema.hojas().values()} | {"modelo", "MODELOS"}
    assert de_hojas - {"modelo", "MODELOS"} <= set(vars(models))
    encontrados = set()
    for archivo, arbol in _fuentes():
        importa = {a.name for n in ast.walk(arbol) if isinstance(n, ast.ImportFrom) and n.module
                   and n.module.split(".")[-1] == "models" and (n.module.startswith("rce") or archivo.startswith("rce/"))
                   for a in n.names}
        importa |= {"MODELOS"} & _nombres(arbol)
        if archivo == "rce/models.py" or importa & de_hojas:
            encontrados.add(archivo)
        if "get_model" in _nombres(arbol):
            encontrados.add(archivo)
    assert encontrados == set(PERMITIDOS)


def test_plantillas_no_escribe_por_su_cuenta():
    arbol = dict(_fuentes())["rce/logica/plantillas.py"]
    usos = [n for n in ast.walk(arbol) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)
            and n.func.id == "modelo"]
    assert len(usos) == 1 and not {"bulk_create", "bulk_update", "update_or_create"} & _nombres(arbol)


def test_sql_crudo_solo_donde_se_conoce():
    con_cursor = {archivo for archivo, arbol in _fuentes() for n in ast.walk(arbol) if isinstance(n, ast.Call)
                  and isinstance(n.func, ast.Attribute) and n.func.attr in ("cursor", "raw", "execute")}
    assert con_cursor == SQL_CRUDO


def test_repo_escribe_en_tres_funciones():
    """Y cada una encola: si aparece otra escritura en repo.py, esta prueba la muestra."""
    arbol = dict(_fuentes())["rce/logica/repo.py"]
    escriben, encolan = set(), set()
    for funcion in (n for n in arbol.body if isinstance(n, ast.FunctionDef)):
        llamadas = {n.func.attr for n in ast.walk(funcion) if isinstance(n, ast.Call)
                    and isinstance(n.func, ast.Attribute)}
        if llamadas & {"save", "delete", "create", "bulk_create", "update", "bulk_update", "update_or_create",
                       "get_or_create"}:
            escriben.add(funcion.name)
        if "encolar" in llamadas:
            encolan.add(funcion.name)
    assert escriben == encolan == {"insertar", "escribir_fila", "borrar_filas"}


@con_base
def test_modelo_es_el_de_la_hoja():
    assert modelo("CONFIG") is models.Config
