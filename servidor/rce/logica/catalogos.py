"""Catálogos del RCE: porte de `catalogo`, `agregarFaseClinica` y `catMatrices` (v2/infra_util.gs, commit de Diego
499358a).

Diego memoriza CONFIG, CATALOGOS y CAT_MATRICES durante UNA petición (`_CAT_MEMO`); aquí se leen de la base en cada
llamada (sin memoria entre peticiones, diseño 6.4), que da lo mismo dentro de una petición."""
from . import config, js
from .camas import VALIDACION, err, leer_donde, leer_todos, ok


def _orden(fila) -> int:
    return js.entero(fila.get("ORDEN")) or 0   # parseInt(r.ORDEN) || 0


def catalogo(tipo) -> list:
    """Valores activos de un catálogo (CATALOGOS, columna TIPO), ordenados por ORDEN (orden estable, como JS)."""
    filas = [f for f in leer_donde("CATALOGOS", "TIPO", tipo) if config.es_verdadero(f.get("ACTIVO"))]
    return [f.get("VALOR") for f in sorted(filas, key=_orden)]


def agregar_fase_clinica(nombre) -> dict:
    """agregarFaseClinica: nombre no vacío, sin duplicado (sin importar mayúsculas), ORDEN = máximo + 1. Sin candado,
    como Diego."""
    from . import repo
    nom = js.recortar(js.texto(js.o(nombre, "")))
    if not nom:
        return err("El nombre de la fase no puede estar vacío.", VALIDACION)
    filas = leer_donde("CATALOGOS", "TIPO", "FASE_CLINICA")
    if any(js.recortar(js.texto(js.o(f.get("VALOR"), ""))).lower() == nom.lower() for f in filas):
        return err(f'La fase "{nom}" ya existe.', VALIDACION)
    maximo = max([0] + [_orden(f) for f in filas])
    repo.insertar("CATALOGOS", {"TIPO": "FASE_CLINICA", "VALOR": nom, "ORDEN": maximo + 1, "ACTIVO": True})
    return ok({"fases": catalogo("FASE_CLINICA"), "entidad": "CATALOGOS", "accion": "agregar fase: " + nom})


def cat_matrices() -> "list | None":
    """catMatrices: las filas activas de CAT_MATRICES ({m, v, u2, u3}) en orden, o None si no hay ninguna."""
    try:
        filas = [r for r in leer_todos("CAT_MATRICES")
                 if config.es_verdadero(r.get("ACTIVA")) and js.verdad(r.get("MATRIZ")) and js.verdad(r.get("VARIABLE"))]
        salida = [{"m": js.recortar(js.texto(r["MATRIZ"])).upper(), "v": js.recortar(js.texto(r["VARIABLE"])).upper(),
                   "u2": js.recortar(js.texto(js.o(r.get("UMBRAL_2"), ""))),
                   "u3": js.recortar(js.texto(js.o(r.get("UMBRAL_3"), "")))}
                  for r in sorted(filas, key=_orden)]
        return salida or None
    except Exception:  # noqa: BLE001 — como Diego: sin la hoja, el cliente usa su matriz por defecto
        return None
