"""Bitácora de repuesto (decisión de Manuel, 14-dic-2026): si la bitácora normal no se puede escribir, la línea se anota
en un cuaderno simple de la misma base y el cambio se guarda igual. La regla no cambia: ningún cambio sin su anotación.

- `anotar(destino, datos, ahora)`: escribe en AUDIT_LOG, MOVIL_AUDITORIA o el registro de accesos; si la tabla está
  dañada, en `rce_x_bitacora_repuesto`, dentro de la misma transacción del cambio. Si tampoco se puede, lanza, y quien
  llama deshace el cambio. Cada intento va en su punto de guardado: un error de la base no deja inservible la
  transacción. Si la base ya la deshizo entera, el punto de guardado no existe, Django lo nota y el repuesto tampoco se
  escribe: nunca queda una anotación de un cambio que no está.
- Un candado ocupado o un interbloqueo no es una bitácora dañada: sube tal cual, sin tocar el repuesto.
- La línea completa (autor, hora, paciente, acción) va cifrada en una sola columna de texto: la tabla no repite las
  columnas, los índices ni la numeración de la normal, que es por donde esa puede fallar.
- Antes de intentar nada, la línea se limpia: lo que el repuesto acepta, la normal también tiene que
  poder aceptarlo. Si no, quedaría atrapada: un emoji partido, `1e400`, un número de 400 cifras o una lista (`_anotable`).
- `traspasar(ahora)`: lo corre solo `kaptus_minuto`, cada minuto, y a mano `rce_bitacora_repuesto`. Copia las líneas a su
  bitácora en orden y, en otra transacción, las borra del repuesto solo si al leerlas de vuelta son iguales. La copia y su
  marca (`traspasada_a`) se confirman juntas: repetirlo o cortarlo a la mitad no duplica ni pierde.
  La línea que no entra o no calza pasa al final de la fila (`intentos`): por muchas que sean, no tapan a las nuevas.

Lo que falla queda en el log sin datos: el destino y el tipo de error."""
import json
import logging
from dataclasses import dataclass
from datetime import datetime
from typing import Callable

from django.db import OperationalError, transaction
from django.db.models import F

from rce import identidad
from rce.enrutador import ALIAS
from rce.models import BitacoraRepuesto, RegistroAcceso
from tens.formato import iso, sin_sustitutos
from tens.servicio.acceso import base_ocupada

registro_log = logging.getLogger("rce")

ACCESOS = "ACCESOS"
LOTE = 50              # líneas por transacción: el candado de las escrituras se suelta entre lotes
LOTES_POR_CORRIDA = 20
ESPERA_CANDADO_S = 5


@dataclass(frozen=True)
class _Destino:
    escribir: Callable   # (datos) -> llave de la fila nueva
    igual: Callable      # (llave, datos) -> ¿la fila dice lo mismo que la línea?
    prueba: Callable     # (ahora) -> una línea sin datos, para probar si se puede escribir


def _hoja(nombre: str, prueba: Callable) -> _Destino:
    def escribir(datos: dict) -> int:
        from . import repo
        return repo.insertar(nombre, datos)

    def igual(fila: int, datos: dict) -> bool:
        from . import repo
        return repo.leer_fila(nombre, fila) == repo.como_queda(nombre, datos)

    return _Destino(escribir, igual, prueba)


def _campos_acceso(datos: dict) -> dict:
    return {**datos, "en": datetime.fromisoformat(datos["en"])}


def _escribir_acceso(datos: dict) -> int:
    return RegistroAcceso.objects.using(ALIAS).create(**_campos_acceso(datos)).pk


def _igual_acceso(pk: int, datos: dict) -> bool:
    return RegistroAcceso.objects.using(ALIAS).filter(pk=pk).values(*datos).first() == _campos_acceso(datos)


def _prueba_audit(ahora: datetime) -> dict:
    from . import fechas, ids
    return {"ID": ids.nuevo_uid("AUD", ahora), "TIMESTAMP": fechas.ahora_ts(ahora), "ACCION": "PRUEBA_SALUD",
            "RESUMEN": "prueba"}


DESTINOS = {
    "AUDIT_LOG": _hoja("AUDIT_LOG", _prueba_audit),
    "MOVIL_AUDITORIA": _hoja("MOVIL_AUDITORIA", lambda ahora: {"registradoEn": iso(ahora), "accion": "prueba_salud"}),
    ACCESOS: _Destino(_escribir_acceso, _igual_acceso, lambda ahora: {
        "en": ahora.isoformat(), "quien": "", "desde": "", "accion": "prueba_salud", "episodios": ["prueba"]}),
}


def _tabla():
    return BitacoraRepuesto.objects.using(ALIAS)


def es_choque(e: Exception) -> bool:
    """Un candado que no llegó a tiempo o un interbloqueo: se reintenta, no es una bitácora dañada."""
    return isinstance(e, OperationalError) and base_ocupada(e)


# --- Anotar ------------------------------------------------------------------------------------------------------------

def guardar(destino: str, datos: dict, ahora: datetime) -> None:
    """La línea en el repuesto. Llega ya limpia desde `anotar`."""
    with transaction.atomic(using=ALIAS):
        _tabla().create(destino=destino, creado=ahora, linea=identidad.cifrar(json.dumps(datos)))


def _celda(v):
    """Lo que una celda de bitácora admite tal cual; lo demás, como texto."""
    if isinstance(v, (list, tuple, dict)):
        return json.dumps(v, ensure_ascii=False, default=str)
    if isinstance(v, (int, float)) and not isinstance(v, bool) and not abs(v) < 2 ** 53:   # también NaN
        return str(v)
    return v


def _anotable(destino: str, datos: dict) -> dict:
    datos = sin_sustitutos(datos)
    if destino == ACCESOS:
        return {**datos, "episodios": [_celda(e) for e in datos["episodios"]]}
    return {k: _celda(v) for k, v in datos.items()}


def anotar(destino: str, datos: dict, ahora: datetime) -> None:
    datos = _anotable(destino, datos)
    try:
        with transaction.atomic(using=ALIAS):
            DESTINOS[destino].escribir(datos)
        return
    except Exception as e:  # noqa: BLE001 — cualquier daño de la normal, no solo los de la base
        if es_choque(e):
            raise
        causa = e
    try:
        guardar(destino, datos, ahora)
    except Exception as e:
        raise e from causa
    registro_log.error("BITACORA_REPUESTO: %s no se pudo escribir (%s); la línea quedó en el repuesto", destino,
                       type(causa).__name__)


# --- Probar (para /salud) ------------------------------------------------------------------------------------------------

def hay_lineas() -> bool:
    return _tabla().exists()


def _se_puede(hacer: Callable, que: str) -> bool:
    """¿`hacer` corre sin error? Un choque sube. Quien llama deshace lo escrito."""
    try:
        with transaction.atomic(using=ALIAS):
            hacer()
        return True
    except Exception as e:  # noqa: BLE001 — sin el mensaje: basta el tipo
        if es_choque(e):
            raise
        registro_log.error("BITACORA_PRUEBA: %s no se puede escribir (%s)", que, type(e).__name__)
        return False


def _destino_sano(destino: str, ahora: datetime) -> bool:
    d = DESTINOS[destino]
    return _se_puede(lambda: d.escribir(d.prueba(ahora)), destino)


def probar(ahora: datetime) -> str:
    """«ok», «repuesto» (la normal está rota: se guarda en el repuesto), «por_traspasar» (las dos andan y quedan líneas
    por devolver), «sin_repuesto» (la normal anda y el repuesto no) o «falla» (ninguna de las dos: nadie puede guardar).
    «repuesto» manda sobre «por_traspasar»: una línea que espera no puede tapar una bitácora rota. Escribe de verdad y lo deshace siempre."""
    with transaction.atomic(using=ALIAS):
        normal = all([_destino_sano(d, ahora) for d in DESTINOS])
        esperan = []
        repuesto = _se_puede(lambda: (esperan.append(hay_lineas()), guardar("PRUEBA", {}, ahora)), "el repuesto")
        transaction.set_rollback(True, using=ALIAS)
    if not normal:
        return "repuesto" if repuesto else "falla"
    if not repuesto:
        return "sin_repuesto"
    return "por_traspasar" if esperan[0] else "ok"


# --- Traspasar ------------------------------------------------------------------------------------------------------------

def _abrir(linea: BitacoraRepuesto) -> dict:
    return json.loads(identidad.descifrar(linea.linea))


def traspasar(ahora: datetime) -> dict:
    """{traspasadas, sin_traspasar, no_calzan, quedan}. Lanza `candado.Ocupado` si otra escritura no suelta el candado:
    lo confirmado hasta ahí queda bien y la próxima corrida sigue."""
    r = {"traspasadas": 0, "sin_traspasar": 0, "no_calzan": 0, "quedan": 0}
    if hay_lineas():
        r["sin_traspasar"] = _copiar(ahora)
        r["traspasadas"], r["no_calzan"] = _comprobar_y_borrar()
        r["quedan"] = _tabla().count()
    return r


def frase(r: dict) -> str:
    return (f"Bitácora de repuesto: {r['traspasadas']} línea(s) traspasadas, {r['sin_traspasar']} sin traspasar, "
            f"{r['no_calzan']} que no calzan; quedan {r['quedan']}.")


def _por_lotes(un_lote: Callable):
    """Corre `un_lote(vistas)` -> (ids que miró, resultado), cada uno en su transacción con el candado, y entrega cada
    resultado recién cuando quedó confirmado. `vistas` son los de los lotes anteriores: en una corrida ninguna línea se
    mira dos veces. Termina cuando un lote no encuentra líneas (None)."""
    from . import indivisible
    vistas = set()
    for _ in range(LOTES_POR_CORRIDA):
        hecho = indivisible.todo_o_nada(lambda: un_lote(vistas), espera_s=ESPERA_CANDADO_S)
        if hecho is None:
            return
        ids, resultado = hecho
        vistas.update(ids)
        yield resultado


def _siguientes(tabla, vistas: set) -> list:
    """El próximo lote: primero las que nunca fallaron, en el orden en que se anotaron."""
    return list(tabla.exclude(pk__in=vistas).order_by("intentos", "pk")[:LOTE])


def _al_final(pks: list) -> None:
    if pks:
        _tabla().filter(pk__in=pks).update(intentos=F("intentos") + 1)


def _copiar(ahora: datetime) -> int:
    """Copia a su bitácora las líneas sin marca, en orden. Devuelve cuántas siguen sin traspasar."""
    rotos = set()

    def lote(vistas: set):
        lineas = _siguientes(_tabla().filter(traspasada_a=None).exclude(destino__in=rotos), vistas)
        malas = []
        for linea in lineas:
            if linea.destino in rotos or _copiar_una(linea):
                continue
            # ¿Es esta línea o es la bitácora entera? Si es la bitácora, las demás esperan: conservan su orden.
            if linea.destino not in DESTINOS or not _sano_sin_dejar_rastro(linea.destino, ahora):
                rotos.add(linea.destino)
            else:
                malas.append(linea.pk)
        _al_final(malas)
        return ([x.pk for x in lineas], None) if lineas else None

    for _ in _por_lotes(lote):
        pass
    return _tabla().filter(traspasada_a=None).count()


def lineas(destino: str) -> list:
    """Las líneas que esperan en el repuesto (celdas), en orden. Para las reglas que se deciden leyendo la bitácora."""
    return [_abrir(x) for x in _tabla().filter(destino=destino).order_by("pk")]


def _copiar_una(linea: BitacoraRepuesto) -> bool:
    try:
        with transaction.atomic(using=ALIAS):
            llave = DESTINOS[linea.destino].escribir(_abrir(linea))
            _tabla().filter(pk=linea.pk).update(traspasada_a=llave)
        return True
    except Exception as e:  # noqa: BLE001
        if es_choque(e):
            raise
        registro_log.error("BITACORA_REPUESTO: una línea de %s no se pudo traspasar (%s)", linea.destino, type(e).__name__)
        return False


def _sano_sin_dejar_rastro(destino: str, ahora: datetime) -> bool:
    with transaction.atomic(using=ALIAS):
        sano = _destino_sano(destino, ahora)
        transaction.set_rollback(True, using=ALIAS)
    return sano


def _comprobar_y_borrar() -> tuple:
    """Borra del repuesto las líneas que, ya confirmadas en su bitácora, se leen iguales. (borradas, las que no calzan)."""
    def lote(vistas: set):
        lineas = _siguientes(_tabla().exclude(traspasada_a=None), vistas)
        ids = [x.pk for x in lineas]
        bien = [x.pk for x in lineas if _calza(x)]
        _tabla().filter(pk__in=bien).delete()
        _al_final([pk for pk in ids if pk not in bien])
        return (ids, (len(bien), len(lineas) - len(bien))) if lineas else None

    lotes = list(_por_lotes(lote))
    return sum(b for b, _ in lotes), sum(m for _, m in lotes)


def _calza(linea: BitacoraRepuesto) -> bool:
    try:
        with transaction.atomic(using=ALIAS):
            if DESTINOS[linea.destino].igual(linea.traspasada_a, _abrir(linea)):
                return True
    except Exception as e:  # noqa: BLE001
        if es_choque(e):
            raise
        registro_log.error("BITACORA_REPUESTO: no se pudo comprobar una línea de %s (%s)", linea.destino, type(e).__name__)
        return False
    registro_log.error("BITACORA_REPUESTO: una línea de %s no quedó igual al traspasarla; sigue en el repuesto", linea.destino)
    return False
