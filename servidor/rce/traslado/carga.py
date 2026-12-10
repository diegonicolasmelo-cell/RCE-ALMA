"""Programa de traslado (diseño de la mudanza, 6.7 punto 1): llena la base clínica desde una exportación.

Es **repetible**: cada tabla queda como espejo de su hoja. Una fila que no cambió no se toca (se reconoce por su
huella), una que cambió se reescribe y una que ya no está en la hoja se borra; correrlo dos veces sobre la misma
exportación no cambia nada la segunda vez. Todo ocurre en una transacción: o queda completo o no queda nada."""
from collections import Counter

from django.db import transaction
from django.utils import timezone

from .. import esquema
from ..models import CorridaTraslado, FilaHuerfana, PropiedadScript, modelo
from . import filas as reglas
from .lector import Exportacion

LOTE = 50


class ErrorDeTraslado(Exception):
    """El traslado no se puede hacer con esta exportación. El mensaje no trae datos de la planilla."""


def clasificar_hojas(exportacion: Exportacion, ignorar=()) -> dict:
    """Qué hacer con cada hoja de la exportación y cuáles del esquema faltan."""
    presentes = exportacion.nombres()
    conocidas = esquema.hojas()
    del_esquema = [h for h in ignorar if h in conocidas or h in esquema.HOJAS_QUE_DEBEN_ESTAR_VACIAS]
    if del_esquema:
        # Ignorar una hoja clínica vaciaría su tabla y las comprobaciones darían limpio: no se permite.
        raise ErrorDeTraslado("No se puede ignorar una hoja del esquema: " + ", ".join(sorted(del_esquema)) + ".")
    ignoradas = [h for h in presentes if h in esquema.HOJAS_IGNORADAS or h in ignorar]
    vaciables = [h for h in presentes if h in esquema.HOJAS_QUE_DEBEN_ESTAR_VACIAS]
    return {
        "a_trasladar": [h for h in conocidas if h in presentes and h not in ignoradas],
        "ignoradas": ignoradas,
        "deben_estar_vacias": vaciables,
        "desconocidas": [h for h in presentes if h not in conocidas and h not in ignoradas and h not in vaciables],
        "faltantes": [h for h in conocidas if h not in presentes and h not in esquema.HOJAS_OPCIONALES],
    }


def _trasladar_hoja(exportacion: Exportacion, nombre: str, alias: str) -> dict:
    definicion = esquema.hoja(nombre)
    leida = exportacion.hoja(nombre)
    Modelo = modelo(nombre)
    tabla = Modelo.objects.using(alias)
    existentes = dict(tabla.values_list("fila", "x_huella"))
    nuevas, cambiadas, iguales, crudas, desbordadas = [], [], 0, Counter(), 0
    for fila, celdas in leida.filas:
        campos = reglas.campos_de(definicion, celdas)
        crudas.update(campos["x_crudo"].keys())
        desbordadas += len(campos["x_desborde"])
        if fila not in existentes:
            nuevas.append(Modelo(fila=fila, **campos))
        elif existentes[fila] != campos["x_huella"]:
            cambiadas.append(Modelo(fila=fila, **campos))
        else:
            iguales += 1
    en_hoja = {fila for fila, _ in leida.filas}
    sobrantes = [fila for fila in existentes if fila not in en_hoja]
    a_borrar = sobrantes + [objeto.fila for objeto in cambiadas]
    for desde in range(0, len(a_borrar), 500):
        tabla.filter(fila__in=a_borrar[desde:desde + 500]).delete()
    tabla.bulk_create(nuevas + cambiadas, batch_size=LOTE)
    return {
        "filas": len(leida.filas), "creadas": len(nuevas), "cambiadas": len(cambiadas), "iguales": iguales,
        "borradas": len(sobrantes), "filas_vacias": leida.filas_vacias, "fuera_de_tipo": dict(sorted(crudas.items())),
        "celdas_en_desborde": desbordadas, "columnas_desconocidas": leida.desconocidas, "columnas_faltantes": leida.faltantes,
    }


def _trasladar_propiedades(exportacion: Exportacion, alias: str) -> dict:
    propiedades = exportacion.propiedades()
    validas = {clave: valor for clave, valor in propiedades.items() if esquema.propiedad_se_traslada(clave)}
    tabla = PropiedadScript.objects.using(alias)
    actuales = dict(tabla.values_list("clave", "valor"))
    tabla.exclude(clave__in=list(validas)).delete()
    for clave, valor in validas.items():
        if actuales.get(clave) != valor:
            tabla.update_or_create(clave=clave, defaults={"valor": valor})
    return {"trasladadas": len(validas), "no_trasladadas": len(propiedades) - len(validas)}


def filas_de_la_base(alias: str, hojas) -> dict:
    """{hoja: [(fila, celdas)]} leyendo de la base y devolviendo cada fila a su forma de planilla."""
    resultado = {}
    for nombre in hojas:
        definicion = esquema.hoja(nombre)
        resultado[nombre] = [
            (objeto.fila, reglas.celdas_de(definicion, objeto))
            for objeto in modelo(nombre).objects.using(alias).order_by("fila").iterator(chunk_size=200)
        ]
    return resultado


def _marcar_huerfanas(alias: str) -> dict:
    hojas = sorted(set(reglas.hojas_con_episodio()) | set(esquema.HOJAS_DE_PACIENTES))
    calculadas = reglas.huerfanas(filas_de_la_base(alias, hojas))
    tabla = FilaHuerfana.objects.using(alias)
    actuales = set(tabla.values_list("hoja", "fila", "motivo"))
    for hoja, fila, motivo in actuales - calculadas:
        tabla.filter(hoja=hoja, fila=fila, motivo=motivo).delete()
    tabla.bulk_create([FilaHuerfana(hoja=h, fila=f, motivo=m) for h, f, m in sorted(calculadas - actuales)])
    return dict(sorted(Counter(motivo for _, _, motivo in calculadas).items()))


def trasladar(exportacion: Exportacion, alias: str, ignorar=()) -> dict:
    """Carga la exportación en la base `alias` y devuelve el resumen (también queda en CorridaTraslado)."""
    clases = clasificar_hojas(exportacion, ignorar)
    for nombre in clases["deben_estar_vacias"]:
        if exportacion.tiene_datos(nombre):
            raise ErrorDeTraslado(f"La hoja {nombre} trae filas: hay que vaciarla antes de trasladar.")
    # La base queda como espejo de la exportación: una hoja que falta dejaría su tabla vacía, y una desconocida se
    # perdería sin aviso. Ninguna de las dos pasa sola: o se corrige la exportación o se declara con --ignorar-hoja.
    if clases["faltantes"]:
        raise ErrorDeTraslado("Faltan hojas del esquema en la exportación: " + ", ".join(clases["faltantes"]) + ".")
    if clases["desconocidas"]:
        raise ErrorDeTraslado("La exportación trae hojas que el esquema no conoce (decláralas con --ignorar-hoja): "
                              + ", ".join(clases["desconocidas"]) + ".")
    inicio = timezone.now()
    with transaction.atomic(using=alias):
        resumen = {
            "hojas": {nombre: _trasladar_hoja(exportacion, nombre, alias) for nombre in clases["a_trasladar"]},
            "hojas_ignoradas": clases["ignoradas"] + clases["deben_estar_vacias"],
            "hojas_desconocidas": clases["desconocidas"],
            "hojas_faltantes": clases["faltantes"],
        }
        # Una hoja del esquema que la exportación no trae deja su tabla vacía: la base es espejo de la exportación.
        for nombre in esquema.hojas():
            if nombre not in clases["a_trasladar"]:
                modelo(nombre).objects.using(alias).all().delete()
        resumen["propiedades"] = _trasladar_propiedades(exportacion, alias)
        resumen["huerfanas"] = _marcar_huerfanas(alias)
        CorridaTraslado.objects.using(alias).create(
            inicio=inicio, fin=timezone.now(), origen=exportacion.origen, generado_en=exportacion.generado_en,
            resumen=resumen,
        )
    return resumen


def sin_cambios(resumen: dict) -> bool:
    """¿Esta corrida no creó, cambió ni borró ninguna fila? (lo que debe pasar al repetir un traslado)."""
    return all(h["creadas"] == h["cambiadas"] == h["borradas"] == 0 for h in resumen["hojas"].values())
