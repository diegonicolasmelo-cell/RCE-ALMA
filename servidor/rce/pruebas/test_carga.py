"""T8: el programa de traslado carga la exportación, es repetible y protege la identidad."""
import json

import pytest
from django.db import connections

from rce import esquema, identidad, inventados, models
from rce.enrutador import ALIAS
from rce.pruebas.conftest import con_base
from rce.traslado import carga, filas

pytestmark = con_base


def test_carga_todas_las_hojas_con_sus_filas(cargada, exportacion):
    for nombre in esquema.hojas():
        esperadas = len(exportacion.hoja(nombre).filas) if nombre in exportacion.nombres() else 0
        assert models.modelo(nombre).objects.count() == esperadas, nombre
        if nombre in cargada["hojas"]:
            assert cargada["hojas"][nombre]["creadas"] == esperadas
    assert sum(h["filas"] for h in cargada["hojas"].values()) > 500
    assert cargada["hojas_ignoradas"] == ["REM_28", "_llaves_para_rce", "MOVIL_PENDIENTES_RCE"]
    assert cargada["hojas_desconocidas"] == [] and cargada["hojas_faltantes"] == []


def test_la_fila_conserva_su_numero_en_la_planilla(cargada, exportacion):
    en_hoja = [fila for fila, _ in exportacion.hoja("EVOLUCIONES").filas]
    assert list(models.Evoluciones.objects.values_list("fila", flat=True)) == en_hoja
    assert en_hoja[0] == 4                      # tres filas de encabezado
    assert 9 not in en_hoja                     # la fila vacía en medio no se carga, pero no corre los números
    assert cargada["hojas"]["EVOLUCIONES"]["filas_vacias"] == 1
    assert models.CamasEstado.objects.order_by("fila").first().fila == 3


def test_cada_fila_vuelve_a_ser_la_de_la_planilla(cargada, exportacion):
    for nombre in ("EVOLUCIONES", "CAMAS_ESTADO", "ARCHIVO_PACIENTES", "TIMELINE", "MOVIL_CONTROLES", "KAPTUS_EVENTOS"):
        definicion = esquema.hoja(nombre)
        en_base = {o.fila: filas.celdas_de(definicion, o) for o in models.modelo(nombre).objects.all()}
        assert en_base == dict(exportacion.hoja(nombre).filas), nombre


def test_repetir_el_traslado_no_cambia_nada(cargada, exportacion):
    antes = {n: list(m.objects.values_list("fila", "x_huella")) for n, m in models.MODELOS.items()}
    cifrado_antes = models.CamasEstado.objects.get(fila=3).NOMBRE
    segunda = carga.trasladar(exportacion, ALIAS)
    assert carga.sin_cambios(segunda)
    assert all(h["iguales"] == h["filas"] for h in segunda["hojas"].values())
    assert antes == {n: list(m.objects.values_list("fila", "x_huella")) for n, m in models.MODELOS.items()}
    assert models.CamasEstado.objects.get(fila=3).NOMBRE == cifrado_antes  # la fila ni se reescribió
    assert models.FilaHuerfana.objects.count() == sum(cargada["huerfanas"].values())
    assert models.CorridaTraslado.objects.count() == 2


def test_una_fila_cambiada_se_reescribe_una_borrada_se_borra_y_una_nueva_se_agrega(cargada, copia):
    copia.poner("TIMELINE", 2, "TIPO", "cambiado")
    valores = copia.valores("KAPTUS_EVENTOS")
    borrada = valores.pop()
    copia.guardar("KAPTUS_EVENTOS", valores)
    valores = copia.valores("KAPTUS_CONTROLES")
    copia.guardar("KAPTUS_CONTROLES", valores + [["nuevo-control"]])
    resumen = carga.trasladar(copia.exportacion(), ALIAS)
    assert (resumen["hojas"]["TIMELINE"]["cambiadas"], resumen["hojas"]["TIMELINE"]["creadas"]) == (1, 0)
    assert models.Timeline.objects.get(fila=2).TIPO == "cambiado"
    assert resumen["hojas"]["KAPTUS_EVENTOS"]["borradas"] == 1 and borrada
    assert resumen["hojas"]["KAPTUS_CONTROLES"]["creadas"] == 1
    assert models.KaptusControles.objects.order_by("-fila").first().ID_CONTROL == "nuevo-control"
    assert not carga.sin_cambios(resumen)


def test_una_hoja_que_deja_de_venir_queda_vacia(cargada, copia):
    assert models.Importar.objects.exists()
    copia.quitar_hoja("IMPORTAR")  # opcional: puede no venir
    resumen = carga.trasladar(copia.exportacion(), ALIAS)
    assert not models.Importar.objects.exists() and resumen["hojas_faltantes"] == []


def test_si_falla_no_queda_nada_a_medias(db, copia):
    copia.guardar("VENTILADORES", [["ID_VM", "ID_VM"]])  # encabezado repetido: la hoja no se puede leer
    with pytest.raises(Exception):
        carga.trasladar(copia.exportacion(), ALIAS)
    assert not models.Evoluciones.objects.exists() and not models.CorridaTraslado.objects.exists()


def test_la_cola_de_pendientes_con_filas_frena_el_traslado(db, copia):
    copia.guardar("MOVIL_PENDIENTES_RCE", [["id", "creado", "json"], ["p1", "2026-12-01T00:00:00.000Z", "{}"]])
    with pytest.raises(carga.ErrorDeTraslado, match="MOVIL_PENDIENTES_RCE"):
        carga.trasladar(copia.exportacion(), ALIAS)
    assert not models.Evoluciones.objects.exists()


def test_una_hoja_desconocida_frena_el_traslado_hasta_que_se_declara(cargada, copia):
    copia.guardar("HOJA_DE_BORRADOR", [["a"], ["b"]])
    with pytest.raises(carga.ErrorDeTraslado, match="HOJA_DE_BORRADOR"):
        carga.trasladar(copia.exportacion(), ALIAS)
    resumen = carga.trasladar(copia.exportacion(), ALIAS, ignorar=["HOJA_DE_BORRADOR"])
    assert resumen["hojas_desconocidas"] == [] and "HOJA_DE_BORRADOR" in resumen["hojas_ignoradas"]
    assert carga.sin_cambios(resumen)


def test_una_hoja_del_esquema_que_falta_frena_el_traslado_y_no_vacia_su_tabla(cargada, copia):
    antes = models.Timeline.objects.count()
    copia.quitar_hoja("TIMELINE")
    with pytest.raises(carga.ErrorDeTraslado, match="Faltan hojas del esquema.*TIMELINE"):
        carga.trasladar(copia.exportacion(), ALIAS)
    assert models.Timeline.objects.count() == antes > 0


@pytest.mark.parametrize("hoja", ["EVOLUCIONES", "ARCHIVO_PACIENTES", "MOVIL_CONTROLES", "MOVIL_PENDIENTES_RCE"])
def test_no_se_puede_ignorar_una_hoja_del_esquema(cargada, exportacion, hoja):
    """Ignorar una hoja clínica vaciaría su tabla y las comprobaciones darían limpio (revisión del PR #41)."""
    antes = models.Evoluciones.objects.count()
    with pytest.raises(carga.ErrorDeTraslado, match="No se puede ignorar una hoja del esquema"):
        carga.trasladar(exportacion, ALIAS, ignorar=[hoja])
    assert models.Evoluciones.objects.count() == antes > 0


def test_si_cambia_el_esquema_de_una_hoja_sus_filas_se_reescriben(cargada, exportacion, monkeypatch):
    """La huella de la fila lleva la firma del esquema: una columna que pasa a conocida no se queda en x_extras."""
    monkeypatch.setattr(esquema.Hoja, "firma", property(lambda self: "otra-firma"))
    resumen = carga.trasladar(exportacion, ALIAS)
    assert all(h["cambiadas"] == h["filas"] and h["creadas"] == 0 for h in resumen["hojas"].values())


# ── identidad ──

def _texto_de_la_tabla(tabla: str) -> str:
    """Todo lo que la tabla guarda, leído con SQL directo (sin pasar por el modelo ni descifrar)."""
    conexion = connections[ALIAS]
    with conexion.cursor() as cursor:
        cursor.execute(f"SELECT * FROM {conexion.ops.quote_name(tabla)}")
        return json.dumps(cursor.fetchall(), default=str, ensure_ascii=False)


def _valores_de_la_columna(tabla: str, columna: str) -> set:
    """Los valores de una columna tal como están en la base (SQL directo), más lo que haya en x_crudo/x_desborde."""
    conexion = connections[ALIAS]
    with conexion.cursor() as cursor:
        cursor.execute(f"SELECT {conexion.ops.quote_name(columna)}, x_crudo, x_desborde FROM {conexion.ops.quote_name(tabla)}")
        filas = cursor.fetchall()
    valores = set()
    for valor, crudo, desborde in filas:
        valores.add(str(valor))
        for extra in (crudo, desborde):
            extra = json.loads(extra) if isinstance(extra, str) else (extra or {})
            if columna in extra:
                valores.add(str(extra[columna]))
    return valores


def test_nombre_rut_y_ficha_quedan_cifrados_en_la_base(cargada, exportacion):
    for nombre, columnas in esquema.IDENTIDAD.items():
        if nombre not in exportacion.nombres():
            continue
        guardado = _texto_de_la_tabla(esquema.hoja(nombre).tabla)
        for _, celdas in exportacion.hoja(nombre).filas:
            for columna in columnas:
                if columna not in celdas:
                    continue
                valor = str(celdas[columna])
                if len(valor) >= 12:
                    assert valor not in guardado, f"{nombre}.{columna} en claro"
                else:   # un valor corto («ok», «estable») puede estar en otra columna o dentro de un cifrado
                    assert valor not in _valores_de_la_columna(esquema.hoja(nombre).tabla, columna), \
                        f"{nombre}.{columna} en claro"
    todo = "".join(_texto_de_la_tabla(h.tabla) for h in esquema.hojas().values())
    for en_claro in ("Ñandú", "Güemes", "99.990.", "9999001", "FICHA-INV", "Sin nombre", "cifrado-inventado"):
        assert en_claro not in todo, en_claro


def test_el_nombre_se_abre_con_la_llave(cargada, exportacion):
    cama9 = models.CamasEstado.objects.get(ID_CAMA="9")
    assert identidad.descifrar(cama9.NOMBRE) == "Ñandú Güemes-Muñoz 🫁 José María"
    cama11 = models.CamasEstado.objects.get(ID_CAMA="11")
    assert identidad.descifrar(cama11.RUT) == 99_990_011 and cama11.x_crudo == {}  # RUT numérico: cifrado, no en crudo


def test_la_huella_del_rut_encuentra_el_reingreso(cargada):
    cama1 = models.CamasEstado.objects.get(ID_CAMA="1")
    assert len(cama1.x_huella_rut) == 64
    reingresos = models.ArchivoPacientes.objects.filter(x_huella_rut=cama1.x_huella_rut)
    assert reingresos.count() == 1  # la misma persona, con el RUT escrito sin puntos ni guion
    assert identidad.descifrar(reingresos.get().RUT) != identidad.descifrar(cama1.RUT)
    assert models.CamasEstado.objects.get(ID_CAMA="6").x_huella_rut == ""  # cama vacía


def test_las_columnas_desconocidas_se_guardan_cifradas(cargada, exportacion):
    con_extra = models.Timeline.objects.exclude(x_extras="").first()
    assert con_extra is not None
    assert list(identidad.descifrar(con_extra.x_extras)) == [inventados.COLUMNA_DESCONOCIDA]
    assert cargada["hojas"]["TIMELINE"]["columnas_desconocidas"] == [inventados.COLUMNA_DESCONOCIDA]


def test_los_pin_no_se_copian(cargada):
    assert set(models.Kinesiologos.objects.values_list("PIN_SAL", "PIN_HUELLA")) == {("", "")}
    assert set(models.MovilUsuarios.objects.values_list("sal", "hashPin")) == {("", "")}
    assert "inventada" not in _texto_de_la_tabla("rce_kinesiologos") + _texto_de_la_tabla("rce_movil_usuarios")
    assert models.MovilUsuarios.objects.filter(rol="ROL_DESCONOCIDO").count() == 1  # se traslada tal cual (D5 es de la etapa 4)


# ── fuera de tipo, propiedades, huérfanas, bitácora ──

def test_las_celdas_fuera_de_tipo_quedan_en_crudo_y_la_columna_vacia(cargada):
    fuera = cargada["hojas"]["EVOLUCIONES"]["fuera_de_tipo"]
    assert fuera == {"DIAS_VM": 1, "DIA_ESTADIA": 1, "FASE_JSON": 2, "FECHA_INICIO_VM": 1, "HEMO_MULTI_DVA": 1,
                     "PAC_AISL_LISTA": 1, "PAC_COD": 1, "SED_BNM": 1, "TIMESTAMP": 3, "VENT_FR": 1}
    si = next(e for e in models.Evoluciones.objects.all() if e.x_crudo.get("SED_BNM") == "SI")
    assert si.SED_BNM is None and si.x_crudo == {"SED_BNM": "SI", "HEMO_MULTI_DVA": "TRUE"}
    assert cargada["hojas"]["CAMAS_ESTADO"]["fuera_de_tipo"] == {"EDAD": 1}
    assert models.CamasEstado.objects.get(ID_CAMA="12").EDAD is None


def test_solo_pasan_las_propiedades_que_son_datos(cargada, exportacion):
    claves = set(models.PropiedadScript.objects.values_list("clave", flat=True))
    assert claves == {"MOVIL_DATOS_EPOCA", "MOVIL_RCE_CORR_DESDE", "MOVIL_EPISODIOS_BORRADOS", "MOVIL_REASIGNADOS",
                      "ASIG_TURNO_2026-12-01_D", "ASIG_TURNO_2026-12-01_N"}
    assert cargada["propiedades"] == {"trasladadas": 6, "no_trasladadas": 5}
    assert "inventad" not in _texto_de_la_tabla("rce_x_propiedad_script").replace("@inventado.example", "")
    assert models.PropiedadScript.objects.get(clave="MOVIL_DATOS_EPOCA").valor == exportacion.propiedades()["MOVIL_DATOS_EPOCA"]


def test_las_huerfanas_quedan_marcadas_y_no_se_inventa_su_episodio(cargada):
    marcas = set(models.FilaHuerfana.objects.values_list("hoja", "motivo"))
    assert ("EVOLUCIONES", "sin_episodio") in marcas and ("EVOLUCIONES", "episodio_desconocido") in marcas
    assert ("CAMAS_ESTADO", "episodio_provisorio") in marcas and ("CAMAS_ESTADO", "sin_nombre") in marcas
    assert cargada["huerfanas"]["sin_episodio"] == 1 and cargada["huerfanas"]["episodio_desconocido"] == 1
    sin_episodio = models.FilaHuerfana.objects.get(motivo="sin_episodio")
    assert models.Evoluciones.objects.get(fila=sin_episodio.fila).PATIENT_ID == ""  # se traslada tal cual
    assert not models.FilaHuerfana.objects.filter(hoja="CAMAS_ESTADO", motivo="sin_episodio").exists()  # cama vacía


def test_la_bitacora_no_trae_datos_de_pacientes(cargada):
    corrida = models.CorridaTraslado.objects.get()
    assert corrida.origen.startswith("datos INVENTADOS") and corrida.fin >= corrida.inicio
    texto = json.dumps(corrida.resumen, ensure_ascii=False)
    for en_claro in ("Ñandú", "99.990", "FICHA-INV", "@inventado"):
        assert en_claro not in texto
