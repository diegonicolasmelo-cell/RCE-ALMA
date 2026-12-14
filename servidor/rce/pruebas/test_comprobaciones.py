"""T9: las comprobaciones del traslado dan limpio sobre los inventados y cada una detecta su daño."""
import json

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError

from rce import identidad, models
from rce.enrutador import ALIAS
from rce.pruebas.conftest import con_base
from rce.traslado import carga, comprobaciones, filas
from rce import esquema

pytestmark = con_base


def _por_nombre(informe):
    return {r.nombre: r for r in informe.resultados}


def _fallan(informe):
    return sorted(r.nombre for r in informe.resultados if not r.ok)


def test_limpio_sobre_los_datos_inventados(cargada, exportacion):
    informe = comprobaciones.comprobar(exportacion, ALIAS)
    assert informe.limpio, informe.lineas()
    assert [r.nombre for r in informe.resultados] == [
        "Hojas", "Filas por hoja", "Filas por episodio", "Huella por episodio con sus evoluciones",
        "Sumas de columnas numéricas", "Celda por celda", "Censo de camas", "Huérfanas", "Propiedades del script"]
    resultados = _por_nombre(informe)
    assert "todas las filas" in resultados["Celda por celda"].detalle
    assert resultados["Censo de camas"].detalle == "20 camas, 17 ocupadas"
    assert "380 columnas" in resultados["Sumas de columnas numéricas"].detalle


def test_las_diferencias_declaradas_se_listan_y_no_fallan(cargada, exportacion):
    declaradas = "\n".join(comprobaciones.comprobar(exportacion, ALIAS).declaradas)
    for esperado in ("EVOLUCIONES: celdas fuera del tipo declarado", "SED_BNM (1)", "TIMESTAMP (3)",
                     "TIMELINE: columnas que el esquema no conoce, guardadas cifradas: COLUMNA_NUEVA_DE_DIEGO",
                     "SUGERENCIAS: columnas del esquema que la hoja no trae: NOTA_COORD",
                     "KINESIOLOGOS: columnas que no se copian (PIN): PIN_SAL, PIN_HUELLA",
                     "hojas que no se trasladan: REM_28, _llaves_para_rce, MOVIL_PENDIENTES_RCE",
                     "hojas opcionales que la exportación no trae: TURNOS",
                     "evoluciones: 1 clave(s) (episodio, TURNO_KEY) repetida(s)",
                     "propiedades del script que no se trasladan (llaves, secretos, pases): 5",
                     "indicadores y REM por mes: NO comparados en esta etapa"):
        assert esperado in declaradas, esperado


# ── cada comprobación detecta su daño (se daña la base después de cargarla) ──

def test_detecta_una_fila_borrada(cargada, exportacion):
    models.Evoluciones.objects.filter(fila=4).delete()
    informe = comprobaciones.comprobar(exportacion, ALIAS)
    assert _fallan(informe) == ["Celda por celda", "Filas por episodio", "Filas por hoja",
                                "Huella por episodio con sus evoluciones", "Sumas de columnas numéricas"]
    assert "EVOLUCIONES fila 4: falta en la base" in _por_nombre(informe)["Celda por celda"].diferencias


def test_detecta_una_fila_duplicada(cargada, exportacion):
    copia = models.Timeline.objects.get(fila=2)
    copia.fila = 9999
    copia.save(force_insert=True)
    informe = comprobaciones.comprobar(exportacion, ALIAS)
    assert {"Filas por hoja", "Filas por episodio", "Celda por celda"} <= set(_fallan(informe))
    assert "TIMELINE fila 9999: sobra en la base" in _por_nombre(informe)["Celda por celda"].diferencias


def test_detecta_un_texto_cambiado(cargada, exportacion):
    models.Evoluciones.objects.filter(fila=4).update(TURNO="X")
    informe = comprobaciones.comprobar(exportacion, ALIAS)
    assert _fallan(informe) == ["Celda por celda", "Huella por episodio con sus evoluciones"]
    assert _por_nombre(informe)["Celda por celda"].diferencias == ["EVOLUCIONES fila 4 columna TURNO: distinta"]


def test_detecta_un_numero_alterado(cargada, exportacion):
    evolucion = next(e for e in models.Evoluciones.objects.all() if e.DIA_ESTADIA is not None)
    models.Evoluciones.objects.filter(fila=evolucion.fila).update(DIA_ESTADIA=evolucion.DIA_ESTADIA + 1)
    informe = comprobaciones.comprobar(exportacion, ALIAS)
    assert "Sumas de columnas numéricas" in _fallan(informe)
    assert _por_nombre(informe)["Sumas de columnas numéricas"].diferencias == ["EVOLUCIONES.DIA_ESTADIA: la suma no coincide"]


def test_detecta_un_nombre_cambiado_sin_mostrarlo(cargada, exportacion):
    models.CamasEstado.objects.filter(ID_CAMA="9").update(NOMBRE=identidad.cifrar("Otro Nombre Inventado"))
    informe = comprobaciones.comprobar(exportacion, ALIAS)
    assert _fallan(informe) == ["Celda por celda", "Censo de camas"]
    texto = "\n".join(informe.lineas())
    assert "CAMAS_ESTADO fila" in texto and "columna NOMBRE: distinta" in texto
    assert "Otro Nombre" not in texto and "Ñandú" not in texto


def test_detecta_una_cama_movida(cargada, exportacion):
    cama1, cama2 = models.CamasEstado.objects.get(ID_CAMA="1"), models.CamasEstado.objects.get(ID_CAMA="2")
    models.CamasEstado.objects.filter(fila=cama1.fila).update(PATIENT_ID=cama2.PATIENT_ID)
    models.CamasEstado.objects.filter(fila=cama2.fila).update(PATIENT_ID=cama1.PATIENT_ID)
    informe = comprobaciones.comprobar(exportacion, ALIAS)
    assert "Censo de camas" in _fallan(informe)
    assert "la lista cama → episodio no coincide" in _por_nombre(informe)["Censo de camas"].diferencias


def test_detecta_un_episodio_cambiado(cargada, exportacion):
    models.Procedimientos.objects.filter(fila=2).update(PATIENT_ID="otro-episodio-inventado")
    informe = comprobaciones.comprobar(exportacion, ALIAS)
    assert _fallan(informe) == ["Celda por celda", "Filas por episodio"]


def test_detecta_una_marca_de_huerfana_perdida_o_de_mas(cargada, exportacion):
    models.FilaHuerfana.objects.filter(motivo="sin_episodio").delete()
    models.FilaHuerfana.objects.create(hoja="TIMELINE", fila=2, motivo="episodio_desconocido")
    informe = comprobaciones.comprobar(exportacion, ALIAS)
    assert _fallan(informe) == ["Huérfanas"]
    assert len(_por_nombre(informe)["Huérfanas"].diferencias) == 2


def test_detecta_una_propiedad_distinta_y_una_secreta_que_se_cuela(cargada, exportacion):
    models.PropiedadScript.objects.filter(clave="MOVIL_DATOS_EPOCA").update(valor="4")
    assert _fallan(comprobaciones.comprobar(exportacion, ALIAS)) == ["Propiedades del script"]
    models.PropiedadScript.objects.filter(clave="MOVIL_DATOS_EPOCA").update(valor=exportacion.propiedades()["MOVIL_DATOS_EPOCA"])
    models.PropiedadScript.objects.create(clave="KAPTUS_SERVIDOR_TOKEN", valor="x")
    assert _fallan(comprobaciones.comprobar(exportacion, ALIAS)) == ["Propiedades del script"]


def test_detecta_una_celda_fuera_de_tipo_perdida(cargada, exportacion):
    evolucion = next(e for e in models.Evoluciones.objects.all() if "SED_BNM" in e.x_crudo)
    models.Evoluciones.objects.filter(fila=evolucion.fila).update(x_crudo={})
    informe = comprobaciones.comprobar(exportacion, ALIAS)
    assert "Celda por celda" in _fallan(informe)


def test_detecta_un_pin_que_se_copio(cargada, exportacion):
    """Si alguien llenara una columna de PIN en la base, no aparece al volver a planilla… pero la tabla lo delata."""
    models.Kinesiologos.objects.filter(fila=2).update(PIN_HUELLA="x")
    definicion = esquema.hoja("KINESIOLOGOS")
    assert "PIN_HUELLA" not in filas.celdas_de(definicion, models.Kinesiologos.objects.get(fila=2))


def test_detecta_hojas_desconocidas_y_faltantes(cargada, copia):
    copia.guardar("HOJA_DE_BORRADOR", [["a"], ["b"]])
    copia.quitar_hoja("TIMELINE")
    informe = comprobaciones.comprobar(copia.exportacion(), ALIAS)
    assert _por_nombre(informe)["Hojas"].diferencias == [
        "hoja desconocida en la exportación: HOJA_DE_BORRADOR", "hoja del esquema que falta en la exportación: TIMELINE"]
    assert "Filas por hoja" in _fallan(informe)  # la base todavía tiene TIMELINE


def test_detecta_la_cola_de_pendientes_con_filas(cargada, copia):
    copia.guardar("MOVIL_PENDIENTES_RCE", [["id", "creado", "json"], ["p1", "2026-12-01T00:00:00.000Z", "{}"]])
    informe = comprobaciones.comprobar(copia.exportacion(), ALIAS)
    assert _por_nombre(informe)["Hojas"].diferencias == ["la hoja MOVIL_PENDIENTES_RCE trae filas y tiene que llegar vacía"]


def test_comprobar_tampoco_deja_ignorar_una_hoja_del_esquema(cargada, exportacion, carpeta_inventada):
    with pytest.raises(carga.ErrorDeTraslado):
        comprobaciones.comprobar(exportacion, ALIAS, ignorar=["EVOLUCIONES"])
    with pytest.raises(CommandError, match="No se puede ignorar"):
        call_command("rce_comprobar", str(carpeta_inventada), ignorar_hoja=["EVOLUCIONES"])


def test_detecta_que_la_planilla_cambio_despues_del_traslado(cargada, copia):
    copia.poner("EVOLUCIONES", 4, "TURNO", "X")
    informe = comprobaciones.comprobar(copia.exportacion(), ALIAS)
    assert _fallan(informe) == ["Celda por celda", "Huella por episodio con sus evoluciones"]


# ── muestreo ──

def test_la_muestra_mira_menos_filas_y_es_repetible(cargada, exportacion):
    todas = _por_nombre(comprobaciones.comprobar(exportacion, ALIAS))["Celda por celda"].detalle
    muestra = _por_nombre(comprobaciones.comprobar(exportacion, ALIAS, muestra=3, semilla=7))["Celda por celda"].detalle
    assert "muestra de 3 filas por hoja, semilla 7" in muestra and muestra != todas
    assert muestra == _por_nombre(comprobaciones.comprobar(exportacion, ALIAS, muestra=3, semilla=7))["Celda por celda"].detalle
    filas_muestra = int(muestra.split(" filas")[0].replace(".", ""))
    assert 0 < filas_muestra <= 3 * len(esquema.hojas())


def test_con_muestra_las_otras_comprobaciones_siguen_viendo_todo(cargada, exportacion):
    models.Evoluciones.objects.filter(fila=40).update(TURNO="X")
    informe = comprobaciones.comprobar(exportacion, ALIAS, muestra=0)
    assert "Huella por episodio con sus evoluciones" in _fallan(informe)  # aunque la muestra no la mire


# ── el informe ──

def test_el_informe_nunca_trae_valores_de_celdas(cargada, exportacion, carpeta_inventada):
    models.Evoluciones.objects.filter(fila=4).update(TURNO="VALOR-NUEVO-SECRETO")
    models.CamasEstado.objects.filter(ID_CAMA="9").update(NOMBRE=identidad.cifrar("Nombre Secreto"))
    texto = "\n".join(comprobaciones.comprobar(exportacion, ALIAS).lineas())
    assert "[DIFERENCIA]" in texto and "Resultado: CON DIFERENCIAS" in texto
    for en_claro in ("VALOR-NUEVO-SECRETO", "Nombre Secreto", "Ñandú", "99.990", "FICHA-INV", "@inventado", "Sin nombre"):
        assert en_claro not in texto
    # Ningún texto de celda de las evoluciones aparece en el informe (más allá de nombres de columnas y hojas).
    celdas = {c for fila in json.loads((carpeta_inventada / "EVOLUCIONES.json").read_text())["valores"][3:]
              for c in fila if isinstance(c, str) and len(c) > 12}
    assert not [c for c in celdas if c in texto]


def test_el_informe_lista_hasta_20_y_cuenta_el_resto(cargada, exportacion):
    models.Evoluciones.objects.update(TURNO="X")
    informe = comprobaciones.comprobar(exportacion, ALIAS)
    resultado = _por_nombre(informe)["Celda por celda"]
    assert len(resultado.diferencias) > 20
    lineas = informe.lineas()
    assert any(f"… y {len(resultado.diferencias) - 20} más" in linea for linea in lineas)
    assert sum(1 for linea in lineas if "columna TURNO: distinta" in linea) == 20


# ── los comandos ──

def test_comandos_trasladar_y_comprobar(db, carpeta_inventada, capsys):
    call_command("rce_trasladar", str(carpeta_inventada))
    salida = capsys.readouterr().out
    assert "EVOLUCIONES: 89 filas (creadas 89, cambiadas 0, borradas 0, sin cambio 0)" in salida
    assert "propiedades: 6 trasladadas, 5 no" in salida and "Ñandú" not in salida
    call_command("rce_comprobar", str(carpeta_inventada))
    assert "Resultado: LIMPIO" in capsys.readouterr().out
    models.Evoluciones.objects.filter(fila=4).update(TURNO="X")
    with pytest.raises(CommandError, match="diferencias"):
        call_command("rce_comprobar", str(carpeta_inventada), muestra=500)
    assert "Resultado: CON DIFERENCIAS" in capsys.readouterr().out


def test_comando_con_carpeta_mala_falla_sin_traza(db, tmp_path):
    with pytest.raises(CommandError, match="manifiesto"):
        call_command("rce_trasladar", str(tmp_path))
    with pytest.raises(CommandError, match="no existe"):
        call_command("rce_comprobar", str(tmp_path / "no-esta"))


def test_comando_exportacion_inventada(tmp_path, capsys):
    call_command("rce_exportacion_inventada", str(tmp_path / "salida"), semilla=5)
    assert "semilla 5" in capsys.readouterr().out
    assert (tmp_path / "salida" / "manifiesto.json").exists() and (tmp_path / "salida" / "EVOLUCIONES.json").exists()
