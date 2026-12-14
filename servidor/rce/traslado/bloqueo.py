"""Cuándo NO se puede trasladar (decisión de Manuel, 14-dic-2026). El traslado deja la base igual a la exportación, incluso
borrando: una vez que el equipo trabaja en Django, correrlo borraría lo que registró.

`carga.trasladar` pregunta `motivo(alias)` dentro de su transacción y con el candado de las escrituras tomado, lo llame
quien lo llame. Se niega si:
1. está la marca «el equipo ya trabaja aquí» (`EquipoEnDjango`; la pone `rce_equipo_en_django --marcar` en el corte);
2. el espejo hacia la planilla está encendido o tiene tareas en la cola;
3. hay filas en una tabla que solo llena Django (la cola del celular, los egresos aplicados, el repuesto de la bitácora);
4. alguna hoja o propiedad no está como la dejó el último traslado: cada corrida guarda el `rastro` de lo que cargó (una
   huella por hoja), y cualquier fila agregada, corregida o borrada después lo cambia. Sin un traslado con rastro, las
   hojas tienen que estar vacías.

Las dos hojas de bitácora quedan fuera del punto 4: entrar, mirar o un rechazo dejan su línea sin cambiar nada clínico, y
mirar la pantalla entre el traslado y la apertura no puede impedir repetirlo. Un cambio clínico siempre toca otra hoja. Por
lo mismo no cuenta el aviso «se publicó la versión…» del buzón: lo agrega solo el sistema la primera vez que alguien abre
la pantalla. Los demás avisos del buzón sí cuentan.

No hay opción para forzarlo. El caso excepcional es un procedimiento con respaldo y OK de Manuel (GUION, «Trasladar otra
vez cuando ya hay datos de Django»)."""
import hashlib
import json

from .. import esquema, identidad
from ..enrutador import ALIAS
from ..espejo import cola
from ..models import (BitacoraRepuesto, CorridaTraslado, EgresoAplicado, EquipoEnDjango, PendienteRce, PropiedadScript,
                      TareaEspejo, modelo)

BITACORAS = ("AUDIT_LOG", "MOVIL_AUDITORIA")
AUTOMATICAS = {"NOTIFICACIONES": ("TIPO", "version")}   # {hoja: (columna, valor)} de las filas que agrega el sistema solo
SOLO_DE_DJANGO = {
    PendienteRce: "lo que el celular mandó y el RCE no confirma",
    EgresoAplicado: "egresos del celular ya aplicados",
    BitacoraRepuesto: "la bitácora de repuesto",
}
PROPIEDADES = "propiedades"


def es_automatica(hoja: str, celdas: dict) -> bool:
    columna, valor = AUTOMATICAS.get(hoja, ("", None))
    return valor is not None and celdas.get(columna) == valor


def _filas(alias: str, hoja: str):
    consulta = modelo(hoja).objects.using(alias)
    if hoja in AUTOMATICAS:
        columna, valor = AUTOMATICAS[hoja]
        consulta = consulta.exclude(**{esquema.hoja(hoja).columna(columna).atributo: valor})
    return consulta.values_list("fila", "x_huella")


def rastro_de_filas(huellas) -> str:
    """Huella de una hoja a partir de sus (fila, x_huella), en cualquier orden. `x_huella` ya lleva llave."""
    return hashlib.sha256("\n".join(f"{fila}:{h}" for fila, h in sorted(huellas)).encode("ascii")).hexdigest()


def rastro_de_propiedades(propiedades: dict) -> str:
    return identidad.huella("rastro:" + json.dumps(sorted(propiedades.items())))


def _rastro_actual(alias: str) -> dict:
    rastro = {h: rastro_de_filas(_filas(alias, h)) for h in esquema.hojas() if h not in BITACORAS}
    rastro[PROPIEDADES] = rastro_de_propiedades(dict(PropiedadScript.objects.using(alias).values_list("clave", "valor")))
    return rastro


def _rastro_del_ultimo_traslado(alias: str) -> dict:
    resumen = CorridaTraslado.objects.using(alias).order_by("-pk").values_list("resumen", flat=True).first() or {}
    return resumen.get("rastro") or {}


def motivos(alias: str) -> list:
    """Todas las razones por las que no se puede trasladar sobre esta base. Nombra hojas y tablas, nunca valores."""
    salida = []
    marca = EquipoEnDjango.objects.using(alias).first()
    if marca is not None:
        salida.append(f"el equipo ya trabaja en Django desde el {marca.desde:%Y-%m-%d %H:%M} UTC (marca del corte)")
    if (alias == ALIAS and cola.encendido()) or TareaEspejo.objects.using(alias).exists():
        salida.append("el espejo hacia la planilla está encendido o tiene tareas en la cola: se borraría lo que Django "
                      "escribió y aún no llegó a la planilla")
    con_filas = [que for m, que in SOLO_DE_DJANGO.items() if m.objects.using(alias).exists()]
    if con_filas:
        salida.append("hay datos que solo escribe Django: " + ", ".join(con_filas))
    guardado, vacia, sin_propiedades = _rastro_del_ultimo_traslado(alias), rastro_de_filas([]), rastro_de_propiedades({})
    distintas = [h for h, r in _rastro_actual(alias).items()
                 if r != guardado.get(h, sin_propiedades if h == PROPIEDADES else vacia)]
    if distintas:
        salida.append("Django escribió después del último traslado, en: " + ", ".join(sorted(distintas)))
    return salida


def motivo(alias: str) -> "str | None":
    return "; ".join(motivos(alias)) or None
