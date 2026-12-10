"""La página de la pantalla del RCE: el `index.html` plano de Diego (sin «cohete») + el adaptador (bloque 4a).

El archivo de Diego NO se edita ni se copia a mano: lo traen `manage.py rce_pantalla_traer` o `empaquetar.sh` desde
el commit anotado en `diego/HUELLA` (`git show <commit>:v2/index.html` de RCE_KINE_DIR) y aquí se sirve solo si su
sha256 es el anotado. Para actualizar la pantalla: cambiar HUELLA a la versión nueva y volver a traerla.

El adaptador (`filtro.js` + `adaptador.js` + `adaptador.css`) se inyecta justo antes del último `</body>`, después de todos los
scripts de Diego, así reemplaza `api()` (y envuelve unas pocas funciones globales) antes del evento `load`."""
import hashlib
import json
from pathlib import Path

from django.conf import settings

AQUI = Path(__file__).resolve().parent
HUELLA = AQUI / "diego" / "HUELLA"


class PantallaNoInstalada(Exception):
    pass


def huella_anotada() -> tuple:
    """(commit, ruta en el repo de Diego, sha256) de diego/HUELLA."""
    commit, ruta, sha = HUELLA.read_text(encoding="utf-8").split()
    return commit, ruta, sha


_cache: dict = {}


def _partes() -> tuple:
    """(antes, después) del punto de inyección, con la huella comprobada. Se cachea por ruta + mtime."""
    ruta = Path(settings.RCE_PANTALLA_INDEX).expanduser()
    try:
        marca = (str(ruta), ruta.stat().st_mtime_ns)
    except OSError:
        raise PantallaNoInstalada("falta la copia congelada") from None
    if _cache.get("marca") == marca:
        return _cache["partes"]
    datos = ruta.read_bytes()
    if hashlib.sha256(datos).hexdigest() != huella_anotada()[2]:
        raise PantallaNoInstalada("la huella no calza")
    html = datos.decode("utf-8")
    corte = html.rfind("</body>")
    if corte < 0:
        raise PantallaNoInstalada("sin </body>")
    partes = (html[:corte], html[corte:])
    _cache.update(marca=marca, partes=partes)
    return partes


def _json_en_html(valor) -> str:
    """JSON seguro dentro de <script type="application/json">: sin «<», «>» ni «&» literales."""
    return (json.dumps(valor, ensure_ascii=False).replace("<", "\\u003c").replace(">", "\\u003e")
            .replace("&", "\\u0026"))


def armar(config: dict) -> str:
    antes, despues = _partes()
    filtro = (AQUI / "filtro.js").read_text(encoding="utf-8")
    js = (AQUI / "adaptador.js").read_text(encoding="utf-8")
    css = (AQUI / "adaptador.css").read_text(encoding="utf-8")
    inyectado = (f'<script type="application/json" id="rce-adaptador-cfg">{_json_en_html(config)}</script>\n'
                 f"<style>{css}</style>\n<script>{filtro}</script>\n<script>{js}</script>\n")
    return antes + inyectado + despues


# CSP: lo más estricta que permite el archivo de Diego. Exige 'unsafe-inline' en script-src (3 bloques <script> en
# línea y ~610 manejadores onclick=/oninput=… en el HTML y en las plantillas que arma) y en style-src (estilos en
# línea). No usa eval ni new Function: sin 'unsafe-eval'. Nada externo: GIS (accounts.google.com) queda bloqueado
# (LOGIN_UI_ACTIVO=false en esta versión). connect-src 'self' impide mandar datos a otro sitio con fetch.
CSP = "; ".join((
    "default-src 'self'",
    "script-src 'self' 'unsafe-inline'",
    "style-src 'self' 'unsafe-inline'",
    "img-src 'self' data: blob:",
    "font-src 'self' data:",
    "connect-src 'self'",
    "worker-src 'none'",
    "object-src 'none'",
    "base-uri 'none'",
    "form-action 'self'",
    "frame-ancestors 'none'",
))


def cabeceras(respuesta) -> None:
    respuesta["Content-Security-Policy"] = CSP
    respuesta["X-Frame-Options"] = "DENY"
    respuesta["X-Content-Type-Options"] = "nosniff"
    respuesta["Referrer-Policy"] = "same-origin"
    respuesta["Cache-Control"] = "no-store"
