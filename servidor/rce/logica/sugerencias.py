"""Sugerencias del equipo (centro de ayuda de la mascota): porte de `guardarSugerencia`, `obtenerSugerencias` y
`setSugerenciaEstado` (v2/svc_turnos.gs, commit de Diego 499358a).

Diferencias deliberadas (reglas de la casa; detalle en servidor/LEEME.md, familia 2f):
- FIRMA y AUTOR_EMAIL salen de la sesión (`ctx`). Si el cliente manda otra firma, NO_AUTORIZADO sin escribir (Diego
  guardaba la firma que mandara el cliente). La pantalla manda la firma elegida en su selector (`sugFirma`).
- Las dos escrituras van bajo `con_candado` (Diego no toma candado) y la lectura de validación de SET_SUGERENCIA_ESTADO
  va dentro; un `repo.actualizar` que no encuentra la fila es el rechazo de Diego («Sugerencia no encontrada»)."""
from tens.formato import cortar_utf16

from . import fechas, js, repo
from .camas import VALIDACION, con_candado, err, ok, s

NO_AUTORIZADO = "NO_AUTORIZADO"
ESTADOS = ("nueva", "considerada", "aplicada", "descartada")


def guardar_sugerencia(datos: dict, ctx: dict, *, ahora) -> dict:
    texto = js.recortar(s(datos.get("texto")))
    texto = cortar_utf16(texto, 1000)
    firma = js.recortar(s(datos.get("firma")))
    if not texto:
        return err("Escribe la sugerencia antes de enviar.", VALIDACION)
    if not firma:
        return err("Falta la firma de quien sugiere.", VALIDACION)
    if firma != js.texto(ctx.get("firma")):
        return err(f"No puedes firmar como {firma}: tu firma es {js.texto(ctx.get('firma'))}.", NO_AUTORIZADO)
    ms = int(ahora.timestamp() * 1000)
    fila = {"ID": f"SUG_{ms}", "TIMESTAMP": fechas.ahora_ts(ahora), "FIRMA": js.texto(ctx.get("firma")),
            "AUTOR_EMAIL": js.o(ctx.get("email"), ""), "TEXTO": texto, "ESTADO": "nueva", "NOTA_COORD": ""}

    def escribir():
        repo.insertar("SUGERENCIAS", fila)
        return ok({"id": fila["ID"], "entidad": "SUGERENCIAS", "accion": "sugerencia"})
    return con_candado("guardarSugerencia", escribir)


def obtener_sugerencias() -> dict:
    filas = [{"id": x.get("ID"), "ts": x.get("TIMESTAMP"), "firma": x.get("FIRMA"), "texto": x.get("TEXTO"),
              "estado": js.o(x.get("ESTADO"), "nueva"), "nota": js.o(x.get("NOTA_COORD"), "")}
             for x in repo.leer("SUGERENCIAS")]
    filas.reverse()   # las más nuevas primero
    return ok(filas)


def set_sugerencia_estado(datos: dict) -> dict:
    id_ = js.texto(js.o(datos.get("id"), ""))
    estado = js.texto(js.o(datos.get("estado"), ""))
    if estado not in ESTADOS:
        return err("Estado desconocido: " + estado, VALIDACION)
    cambios = {"ESTADO": estado}
    if "nota" in datos:
        cambios["NOTA_COORD"] = js.texto(datos["nota"])[:500]

    def escribir():
        if not repo.actualizar("SUGERENCIAS", "ID", id_, cambios):
            return err("Sugerencia no encontrada.", VALIDACION)
        return ok({"id": id_, "estado": estado, "entidad": "SUGERENCIAS", "accion": "estado sugerencia"})
    return con_candado("setSugerenciaEstado", escribir)
