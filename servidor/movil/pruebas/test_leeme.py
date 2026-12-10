"""El LEEME del servidor dice lo mismo que el código de la puerta del celular: la lista numerada de diferencias
deliberadas es `movil/puerta.py::DIFERENCIAS` (mismo orden, mismo texto), nombra cada regla de `paridad.REGLAS`, y
cada diferencia de `paridad/movil/diferencias.json` apunta a una diferencia de esa lista."""
import json
import re
from pathlib import Path

from movil import puerta
from movil.pruebas import paridad

SERVIDOR = Path(__file__).resolve().parents[2]


def _seccion() -> str:
    texto = (SERVIDOR / "LEEME.md").read_text(encoding="utf-8")
    inicio = texto.index("## Puerta del celular de kinesiología")
    fin = texto.index("\n## ", inicio + 1)
    return texto[inicio:fin]


def _subseccion(titulo: str) -> str:
    s = _seccion()
    inicio = s.index("### " + titulo)
    fin = s.find("\n### ", inicio + 1)
    return s[inicio:] if fin < 0 else s[inicio:fin]


def _lista_numerada(texto: str) -> list:
    """Los ítems `N. …` con sus líneas de continuación unidas, en orden; comprueba que los números sean 1..n."""
    items, numeros = [], []
    for linea in texto.splitlines():
        m = re.match(r"^(\d+)\. (.*)$", linea)
        if m:
            numeros.append(int(m.group(1)))
            items.append(m.group(2).strip())
        elif items and linea.startswith("   ") and linea.strip():
            items[-1] += " " + linea.strip()
        elif linea.strip() == "" and items:
            continue
    assert numeros == list(range(1, len(numeros) + 1)), numeros
    return items


def test_diferencias_del_leeme_son_las_de_la_puerta():
    leeme = _lista_numerada(_subseccion("Diferencias deliberadas con `svc_movil.gs`"))
    assert leeme == list(puerta.DIFERENCIAS)


def test_el_leeme_nombra_cada_regla_de_paridad():
    seccion = _seccion()
    faltan = [r for r in paridad.REGLAS if f"`{r}`" not in seccion]
    assert not faltan, f"reglas sin nombrar en servidor/LEEME.md: {faltan}"


def test_cada_diferencia_por_escenario_apunta_a_una_de_la_lista():
    declaradas = json.loads((SERVIDOR / "paridad" / "movil" / "diferencias.json").read_text(encoding="utf-8"))
    for escenario, lista in declaradas.items():
        for d in lista:
            numeros = [int(n) for n in re.findall(r"diferencia (\d+)", d["motivo"])]
            assert numeros, (escenario, d["motivo"])
            assert all(1 <= n <= len(puerta.DIFERENCIAS) for n in numeros), (escenario, d["motivo"])


def test_el_leeme_tiene_las_partes_que_promete():
    seccion = _seccion()
    for titulo in ("Qué atiende", "Cómo se prueba", "Registro de accesos (diseño 6.3)",
                   "Decisiones tomadas sin preguntar (puerta del celular)",
                   "Diferencias deliberadas con `svc_movil.gs`", "Reglas de equivalencia de la paridad",
                   "Comportamientos de Diego portados tal cual (para que él decida)",
                   "Qué no cubre el oráculo", "Qué depende de datos reales o de Diego"):
        assert "### " + titulo in seccion, titulo
    decisiones = _lista_numerada(_subseccion("Decisiones tomadas sin preguntar (puerta del celular)"))
    assert len([d for d in decisiones if d.startswith("**Plan ")]) == 9  # las 9 de la sección 6 del plan
