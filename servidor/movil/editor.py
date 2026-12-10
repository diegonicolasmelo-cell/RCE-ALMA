"""Funciones de editor de svc_movil.gs que un operador corre a mano (no son acciones HTTP). Solo las que la paridad
necesita; pasarán a comandos de Django si coordinación las usa.

- `limpiar_todo(ahora)`: `mov_limpiarTodoCONFIRMAR` — borra las filas de las hojas clínicas del celular (menos la
  fila `_verificacion` de MOVIL_REFERENCIA), abre una época nueva (cada teléfono vacía su copia y re-descarga) y
  deja la lista de borrados vacía."""
import json
from datetime import datetime

from rce.logica import config, js, repo
from rce.logica.candado import bajo_candado
from tens.formato import iso

from . import auditoria

HOJAS_CLINICAS = ("MOVIL_EPISODIOS", "MOVIL_CONTROLES", "MOVIL_EVENTOS", "MOVIL_APK", "MOVIL_REFERENCIA")
VERIFICACION = "_verificacion"


def limpiar_todo(ahora: datetime) -> dict:
    with bajo_candado("movil", 30):
        resumen = {"escrito": False}
        for hoja in HOJAS_CLINICAS:
            filas = [f for f, c in repo.leer_con_fila(hoja)
                     if not (hoja == "MOVIL_REFERENCIA" and js.texto(c.get("episodioId", "")) == VERIFICACION)]
            resumen[hoja] = len(filas)
            repo.borrar_filas(hoja, filas)
        config.fijar_propiedad("MOVIL_DATOS_EPOCA", iso(ahora), ahora)
        config.fijar_propiedad("MOVIL_EPISODIOS_BORRADOS", "[]", ahora)
        auditoria.registrar(ahora, "", "limpieza_total", js.stringify(resumen))
        resumen["escrito"] = True
    return json.loads(js.stringify(resumen))
