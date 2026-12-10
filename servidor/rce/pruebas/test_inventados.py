"""T7: el juego de datos inventados cubre los casos raros del mapa y no trae nada con forma de dato real."""
import json
import re

from rce import esquema, inventados
from rce.traslado.lector import Exportacion


def test_es_determinista(tmp_path):
    assert inventados.generar() == inventados.generar()
    assert inventados.generar(1) != inventados.generar(2)
    a, b = inventados.escribir(tmp_path / "a"), inventados.escribir(tmp_path / "b")
    for archivo in sorted(p.name for p in a.iterdir()):
        assert (a / archivo).read_bytes() == (b / archivo).read_bytes()


def test_trae_todas_las_hojas_del_esquema_menos_la_ausente(exportacion):
    esperadas = set(esquema.hojas()) - {inventados.HOJA_AUSENTE}
    assert esperadas <= set(exportacion.nombres())
    assert {"REM_28", "_llaves_para_rce", "MOVIL_PENDIENTES_RCE"} <= set(exportacion.nombres())
    con_filas = [h for h in esperadas if exportacion.hoja(h).filas]
    assert len(con_filas) == len(esperadas) - 1  # todas menos la que trae solo encabezados


def test_usa_todas_las_columnas_del_esquema(exportacion):
    """Cada columna de cada hoja con filas lleva dato en alguna fila (menos las que el caso quita a propósito)."""
    for nombre in esquema.hojas():
        if nombre in (inventados.HOJA_AUSENTE, inventados.HOJA_SOLO_ENCABEZADOS, "CONFIG"):
            continue
        hoja = exportacion.hoja(nombre)
        usadas = set().union(*(celdas.keys() for _, celdas in hoja.filas))
        esperadas = {c.nombre for c in esquema.hoja(nombre).columnas if not c.excluida} - set(hoja.faltantes)
        sin_uso = esperadas - usadas
        assert len(sin_uso) <= max(2, len(esperadas) // 10), f"{nombre}: {sorted(sin_uso)}"
    assert {c.nombre for c in esquema.hoja("EVOLUCIONES").columnas} == set().union(
        *(celdas.keys() for _, celdas in exportacion.hoja("EVOLUCIONES").filas))


def _celdas(exportacion, hoja, columna):
    return [celdas[columna] for _, celdas in exportacion.hoja(hoja).filas if columna in celdas]


def test_cubre_los_casos_raros_del_mapa(exportacion, carpeta_inventada):
    vistos = set()
    evoluciones = exportacion.valores("EVOLUCIONES")
    if any(fila == [] for fila in evoluciones[3:-1]):
        vistos.add("fila vacía en medio")
    if len({len(fila) for fila in evoluciones[3:]}) > 3:
        vistos.add("filas recortadas")
    if not exportacion.hoja(inventados.HOJA_SOLO_ENCABEZADOS).filas:
        vistos.add("hoja con solo encabezados")
    if exportacion.hoja(inventados.HOJA_CON_COLUMNA_DESCONOCIDA).desconocidas:
        vistos.add("columna desconocida")
    if exportacion.hoja(inventados.HOJA_CON_COLUMNA_FALTANTE).faltantes:
        vistos.add("columna faltante")
    if {"SI", "TRUE"} <= set(_celdas(exportacion, "EVOLUCIONES", "SED_BNM") + _celdas(exportacion, "EVOLUCIONES", "HEMO_MULTI_DVA")):
        vistos.add("texto en columna booleana")
    if "12" in _celdas(exportacion, "EVOLUCIONES", "DIA_ESTADIA") and "74" in _celdas(exportacion, "CAMAS_ESTADO", "EDAD"):
        vistos.add("número como texto")
    if 3.5 in _celdas(exportacion, "EVOLUCIONES", "DIAS_VM"):
        vistos.add("decimal en columna entera")
    if "01/08/2026" in _celdas(exportacion, "EVOLUCIONES", "FECHA_INICIO_VM"):
        vistos.add("fecha en otro formato")
    marcas = _celdas(exportacion, "EVOLUCIONES", "TIMESTAMP")
    if any(m.endswith("-04:00") for m in marcas):
        vistos.add("marca de tiempo con desfase")
    if any(re.fullmatch(r".*T\d\d:\d\d:\d\dZ", m) for m in marcas):
        vistos.add("marca de tiempo sin milisegundos")
    fases = _celdas(exportacion, "EVOLUCIONES", "FASE_JSON")
    if "{mal cerrado" in fases:
        vistos.add("JSON inválido")
    if any(": " in f for f in fases):
        vistos.add("JSON con espacios")
    episodios = [celdas.get("PATIENT_ID") for _, celdas in exportacion.hoja("EVOLUCIONES").filas]
    if None in episodios:
        vistos.add("evolución sin episodio")
    en_camas = _celdas(exportacion, "CAMAS_ESTADO", "PATIENT_ID")
    en_archivo = _celdas(exportacion, "ARCHIVO_PACIENTES", "PATIENT_ID")
    if any(e.startswith("rce-") for e in en_camas):
        vistos.add("episodio provisorio")
    if any(e and e not in en_camas and e not in en_archivo for e in episodios):
        vistos.add("episodio desconocido")
    nombres = _celdas(exportacion, "CAMAS_ESTADO", "NOMBRE")
    if any(n.startswith("Sin nombre") for n in nombres):
        vistos.add("paciente sin nombre")
    if any("ñ" in n and "é" in n and "🫁" in n for n in nombres):
        vistos.add("nombre con tilde, ñ y emoji")
    if any(n.startswith("PRUEBA cama") for n in nombres) and {"19", "20"} <= set(_celdas(exportacion, "CAMAS_ESTADO", "ID_CAMA")):
        vistos.add("camas de prueba")
    if any("PATIENT_ID" not in celdas for _, celdas in exportacion.hoja("CAMAS_ESTADO").filas):
        vistos.add("cama vacía")
    from rce.identidad import normalizar_rut
    ruts_camas = {normalizar_rut(r) for r in _celdas(exportacion, "CAMAS_ESTADO", "RUT")}
    ruts_archivo = _celdas(exportacion, "ARCHIVO_PACIENTES", "RUT")
    if ruts_camas & {normalizar_rut(r) for r in ruts_archivo} and not set(map(str, ruts_archivo)) & set(
            map(str, _celdas(exportacion, "CAMAS_ESTADO", "RUT"))):
        vistos.add("reingreso")  # la misma persona, con el RUT escrito de otra forma
    if any(isinstance(r, int) for r in _celdas(exportacion, "CAMAS_ESTADO", "RUT")):
        vistos.add("RUT como número")
    if set(episodios) & set(_celdas(exportacion, "EVOLUCIONES_ARCHIVO", "PATIENT_ID")):
        vistos.add("episodio en viva y archivo")
    claves = [(c.get("PATIENT_ID"), c.get("TURNO_KEY")) for _, c in exportacion.hoja("EVOLUCIONES").filas]
    if len(set(claves)) < len(claves):
        vistos.add("evolución repetida")
    registros = [json.loads(j) for j in _celdas(exportacion, "MOVIL_CONTROLES", "json")]
    if all("@" in r["rutAutor"] for r in registros):
        vistos.add("rutAutor con correo")
    if "_verificacion" in _celdas(exportacion, "MOVIL_REFERENCIA", "id"):
        vistos.add("fila _verificacion")
    if any(len(t) > 5000 for t in _celdas(exportacion, "EVOLUCIONES", "EX_MP")):
        vistos.add("texto largo")
    if _celdas(exportacion, "EVOLUCIONES", "LEGACY_IPAP_MAX_DUP"):
        vistos.add("columna legada")
    if any(isinstance(v, bool) for v in _celdas(exportacion, "EVOLUCIONES", "UPOT_MEDIDAS")) and all(
            isinstance(v, str) for v in _celdas(exportacion, "CAMAS_ESTADO", "UPOT_MEDIDAS")):
        vistos.add("UPOT_MEDIDAS con dos tipos")
    if any(not esquema.propiedad_se_traslada(c) for c in exportacion.propiedades()):
        vistos.add("propiedades secretas")
    if any(isinstance(v, int) for v in _celdas(exportacion, "EVOLUCIONES", "PAC_COD")):
        vistos.add("número en columna de texto")
    if "REM_28" in exportacion.nombres() and "_llaves_para_rce" in exportacion.nombres():
        vistos.add("hoja que no se traslada")
    kinesiologos = exportacion.valores("KINESIOLOGOS")
    if "sal-inventada" in json.dumps(kinesiologos) and "sal-inventada" in json.dumps(exportacion.valores("MOVIL_USUARIOS")):
        vistos.add("PIN que no se copia")
    assert vistos == set(inventados.CASOS), set(inventados.CASOS) ^ vistos


def test_nada_tiene_forma_de_dato_real(carpeta_inventada):
    """Los RUT son todos del rango inventado y los correos del dominio inventado."""
    texto = "".join(p.read_text(encoding="utf-8") for p in sorted(carpeta_inventada.iterdir()))
    for rut in re.findall(r"\b\d{1,2}\.\d{3}\.\d{3}-[\dkK]\b", texto):
        assert rut.startswith("99.990."), rut
    for correo in re.findall(r"[\w.+-]+@[\w.-]+", texto):
        assert correo.endswith("@inventado.example"), correo
    assert inventados.rut_inventado(0) == "99.990.000-" + inventados._dv(99_990_000)
    assert inventados._dv(12_345_678) == "5" and inventados._dv(6) == "K"  # dígito verificador bien calculado
