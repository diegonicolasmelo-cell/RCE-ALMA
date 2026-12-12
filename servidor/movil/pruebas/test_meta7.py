"""Meta 7 en el CI: el turno inventado contra Django da lo mismo que grabó el Apps Script de Diego (lo guardado, lo que
muestra el RCE y lo que baja al teléfono), salvo las diferencias declaradas. La grabación se regenera con
`node scripts/meta7-guion.cjs grabar` (necesita ~/Developer/RCE-KINE); el CI solo corre el lado Django."""
import copy

import pytest

from movil.pruebas import meta7
from movil.pruebas.conftest import con_bases


@pytest.fixture
def corrida(client, settings):
    # Como en producción (revisión del PR #64, M1): la pantalla entra solo con su cookie; settings_pruebas lo enciende
    # para los corredores de paridad, y con él encendido la meta 7 no vería si la pantalla deja de funcionar sin él.
    settings.RCE_API_TOKEN_CUERPO = False
    return meta7.correr(client, settings)


@con_bases
def test_el_turno_da_lo_mismo_en_django_que_en_apps_script(corrida):
    lista = meta7.comparar(*corrida)
    mal = meta7.fallas(lista)
    assert not mal, "\n".join(meta7.informe(lista, corrida[0]))


@con_bases
def test_el_turno_recorre_lo_que_hace_un_turno(corrida):
    """El guion cubre lo que pide el plan: entrar, tomar camas, controles, eventos, ingreso, traslado, egreso, historia,
    y la pantalla mirando. Si alguien recorta el escenario, esto lo nota."""
    esc, grab, obtenidas, final = corrida
    acciones = [p.get("api") or (p.get("post") or {}).get("accion") or "leer" for p in esc["pasos"]]
    for a in ("login", "misCamas", "sincronizar", "ingresoRce", "guardarHistoria", "historias",
              "GET_TODAS_CAMAS", "GET_HISTORIAL_PACIENTE", "GET_ARCHIVADOS"):
        assert a in acciones, a
    eventos = {x.get("evento") for p in esc["pasos"] for x in (p.get("post") or {}).get("paraRce", [])}
    assert {"TRASLADO", "EGRESO", "PRONO", "METAS", "FILTRO"} <= eventos
    tipos = [f["TIPO"] if "TIPO" in f else f.get("EVENTO") for f in final["hojas"]["KAPTUS_EVENTOS"]]
    assert len(final["hojas"]["KAPTUS_CONTROLES"]) == 4 and len(tipos) == 4
    assert len(final["hojas"]["ARCHIVO_PACIENTES"]) == 1
    # Todo pasó por el enlace: nada quedó en la cola ni fue rechazado.
    for g in grab["pasos"]:
        rce = g["respuesta"].get("rce") if isinstance(g["respuesta"], dict) else None
        if rce:
            assert rce["estado"] == "entregado" and rce["rechazados"] == 0, g


@con_bases
@pytest.mark.parametrize("faceta, donde", [("telefono", "paso"), ("rce", "paso"), ("guardado", "final"),
                                           ("rce", "final"), ("telefono", "final")])
def test_humo_un_cambio_en_django_se_ve_en_su_faceta(corrida, faceta, donde):
    """Si Django guardara, mostrara o bajara otra cosa, el guion tiene que fallar en esa faceta."""
    esc, grab, obtenidas, final = corrida
    obtenidas, final = copy.deepcopy(obtenidas), copy.deepcopy(final)
    if donde == "paso":
        i = next(i for i, p in enumerate(esc["pasos"]) if ("api" in p) == (faceta == "rce"))
        obtenidas[i] = {**obtenidas[i], "ok": "«alterado»"}
    elif faceta == "guardado":
        final["hojas"]["KAPTUS_CONTROLES"][0]["KAP_FC"] = "«alterado»"
    elif faceta == "rce":
        final["vistaRce"]["turnoActual"] = "«alterado»"
    else:
        final["bajada"]["historias"]["ok"] = "«alterado»"
    mal = meta7.fallas(meta7.comparar(esc, grab, obtenidas, final))
    assert mal and {d["faceta"] for d in mal} == {faceta}


@con_bases
def test_una_diferencia_declarada_se_lista_aparte_y_solo_con_el_valor_que_debe_dar_django(corrida):
    esc, grab, obtenidas, final = corrida
    final = copy.deepcopy(final)
    final["hojas"]["KAPTUS_CONTROLES"][0]["KAP_FC"] = "otro"
    declarada = {"faceta": "guardado", "paso": "final", "ruta": "hojas.KAPTUS_CONTROLES[0].KAP_FC",
                 "motivo": "prueba", "leeme": "sección de prueba", "esperadoDjango": "otro"}
    # Las del repo (hoy, las de 0b22283) siguen valiendo; la de prueba se suma y es la única sobre KAPTUS_CONTROLES.
    declaradas = meta7.diferencias() + [declarada]
    lista = meta7.comparar(esc, grab, obtenidas, final, declaradas)
    assert not meta7.fallas(lista)
    assert [d["declarada"] for d in lista if d["ruta"].startswith("hojas.KAPTUS_CONTROLES")] == ["prueba"]
    assert any("declarada" in linea and "LEEME: sección de prueba" in linea for linea in meta7.informe(lista, esc))
    final["hojas"]["KAPTUS_CONTROLES"][0]["KAP_FC"] = "otro más"
    assert meta7.fallas(meta7.comparar(esc, grab, obtenidas, final, declaradas))


def test_toda_diferencia_declarada_trae_faceta_motivo_seccion_y_valor():
    for d in meta7.diferencias():
        assert d.get("faceta") in meta7.FACETAS and d.get("motivo") and d.get("leeme") and "ruta" in d and "paso" in d, d
        assert "esperadoDjango" in d or d.get("sinEsperado"), d


@pytest.mark.parametrize("comando, argumentos", [("meta7_turno", []), ("ensayo_corte", ["/no-existe"])])
def test_los_comandos_del_bloque_6_se_niegan_sin_debug(settings, comando, argumentos):
    from django.core.management import call_command
    from django.core.management.base import CommandError
    settings.DEBUG = False
    with pytest.raises(CommandError, match="DEBUG"):
        call_command(comando, *argumentos)


def test_ensayo_corte_pide_la_carpeta_que_arma_el_guion(settings, tmp_path):
    from django.core.management import call_command
    from django.core.management.base import CommandError
    settings.DEBUG = True
    with pytest.raises(CommandError, match="corte.json"):
        call_command("ensayo_corte", str(tmp_path))


def test_el_escenario_es_inventado():
    texto = (meta7.CARPETA / "escenarios" / "turno.json").read_text(encoding="utf-8")
    import re
    correos = set(re.findall(r"[\w.+-]+@[\w.-]+", texto))
    assert correos and all(c.endswith("@inventado.test") for c in correos), correos
