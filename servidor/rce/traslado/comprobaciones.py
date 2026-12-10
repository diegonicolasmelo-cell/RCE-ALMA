"""Comprobaciones automáticas del traslado (diseño de la mudanza, 6.7 punto 2): la exportación contra la base.

Todas deben dar exacto. Cada una llega al resultado por un camino propio donde se puede: los conteos y las sumas
leen las columnas tipadas con consultas; la comparación celda por celda devuelve cada fila de la base a su forma
de planilla. El informe **nunca muestra el valor de una celda**: solo hoja, fila, columna y el tipo de diferencia.

No se comparan aquí los indicadores ni el REM de cada mes: necesitan las reglas clínicas portadas (etapa 4) y el
simulador de Diego sobre los mismos datos. El informe lo dice en cada corrida."""
import hashlib
import json
import math
import random
from collections import Counter
from dataclasses import dataclass, field

from .. import esquema
from ..models import FilaHuerfana, PropiedadScript, modelo
from . import filas as reglas
from .carga import clasificar_hojas, filas_de_la_base
from .conversion import canonica, iguales
from .lector import Exportacion

LISTADAS = 20  # diferencias que se listan por comprobación; el total siempre se cuenta


@dataclass
class Resultado:
    nombre: str
    detalle: str
    diferencias: list = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.diferencias


@dataclass
class Informe:
    resultados: list
    declaradas: list

    @property
    def limpio(self) -> bool:
        return all(r.ok for r in self.resultados)

    def lineas(self) -> list:
        lineas = []
        for r in self.resultados:
            if r.ok:
                lineas.append(f"  [OK] {r.nombre}: {r.detalle}")
                continue
            lineas.append(f"  [DIFERENCIA] {r.nombre}: {len(r.diferencias)} diferencia(s) ({r.detalle})")
            lineas += [f"      {d}" for d in r.diferencias[:LISTADAS]]
            if len(r.diferencias) > LISTADAS:
                lineas.append(f"      … y {len(r.diferencias) - LISTADAS} más")
        lineas.append("  Diferencias declaradas (no fallan):")
        lineas += [f"      {d}" for d in self.declaradas] or ["      ninguna"]
        lineas.append("  Resultado: " + ("LIMPIO" if self.limpio else "CON DIFERENCIAS"))
        return lineas


def _n(numero: int) -> str:
    return f"{numero:,}".replace(",", ".")


def _hojas(exportacion: Exportacion, clases: dict) -> Resultado:
    diferencias = [f"hoja desconocida en la exportación: {h}" for h in clases["desconocidas"]]
    diferencias += [f"hoja del esquema que falta en la exportación: {h}" for h in clases["faltantes"]]
    diferencias += [f"la hoja {h} trae filas y tiene que llegar vacía" for h in clases["deben_estar_vacias"]
                    if exportacion.tiene_datos(h)]
    return Resultado("Hojas", f"{len(clases['a_trasladar'])} hojas a trasladar", diferencias)


def _filas_por_hoja(origen: dict, alias: str) -> Resultado:
    diferencias, total = [], 0
    for nombre in esquema.hojas():
        esperadas = len(origen.get(nombre, ()))
        en_base = modelo(nombre).objects.using(alias).count()
        total += esperadas
        if esperadas != en_base:
            diferencias.append(f"{nombre}: {esperadas} filas en la exportación, {en_base} en la base")
    return Resultado("Filas por hoja", f"{len(esquema.hojas())} hojas, {_n(total)} filas", diferencias)


def _filas_por_episodio(origen: dict, alias: str) -> Resultado:
    diferencias, episodios = [], set()
    for nombre in reglas.hojas_con_episodio():
        esperadas = Counter(str(celdas.get(esquema.COLUMNA_EPISODIO, "")) for _, celdas in origen.get(nombre, ()))
        # Camino propio: la columna tipada, con lo que haya quedado en x_crudo si el episodio no era texto.
        en_base = Counter()
        consulta = modelo(nombre).objects.using(alias).values_list(esquema.COLUMNA_EPISODIO, "x_crudo")
        for episodio, crudo in consulta.iterator(chunk_size=500):
            en_base[str(crudo.get(esquema.COLUMNA_EPISODIO, episodio))] += 1
        episodios |= set(esperadas)
        distintos = sum(1 for e in set(esperadas) | set(en_base) if esperadas[e] != en_base[e])
        if distintos:
            diferencias.append(f"{nombre}: {distintos} episodio(s) con otra cantidad de filas")
    episodios.discard("")
    return Resultado("Filas por episodio", f"{_n(len(episodios))} episodios en {len(reglas.hojas_con_episodio())} hojas",
                     diferencias)


def _huellas_por_episodio(filas_por_hoja: dict) -> dict:
    por_episodio = {}
    for nombre in esquema.HOJAS_EVOLUCION:
        for fila, celdas in filas_por_hoja.get(nombre, ()):
            episodio = str(celdas.get(esquema.COLUMNA_EPISODIO, ""))
            por_episodio.setdefault(episodio, []).append(
                json.dumps([nombre, fila, {c: canonica(v) for c, v in celdas.items()}], ensure_ascii=False,
                           sort_keys=True, separators=(",", ":")))
    return {
        episodio: hashlib.sha256("\n".join(sorted(lineas)).encode("utf-8")).hexdigest()
        for episodio, lineas in por_episodio.items()
    }


def _huella_por_episodio(origen: dict, base: dict) -> Resultado:
    esperadas, en_base = _huellas_por_episodio(origen), _huellas_por_episodio(base)
    distintos = sum(1 for e in set(esperadas) | set(en_base) if esperadas.get(e) != en_base.get(e))
    diferencias = [f"{distintos} episodio(s) con otra huella de sus evoluciones"] if distintos else []
    return Resultado("Huella por episodio con sus evoluciones", f"{_n(len(esperadas))} episodios", diferencias)


def _suma_del_origen(columna, filas) -> float:
    numeros = []
    for _, celdas in filas:
        celda = celdas.get(columna.nombre)
        if isinstance(celda, (int, float)) and not isinstance(celda, bool) and math.isfinite(celda):
            if columna.tipo == "decimal" or float(celda).is_integer():
                numeros.append(celda)
    return math.fsum(numeros)


def _sumas(origen: dict, alias: str) -> Resultado:
    diferencias, comparadas = [], 0
    for nombre, definicion in esquema.hojas().items():
        columnas = [c for c in definicion.columnas if c.tipo in esquema.TIPOS_NUMERICOS and not c.excluida
                    and not c.identidad]
        if not columnas:
            continue
        valores = list(modelo(nombre).objects.using(alias).values_list(*[c.atributo for c in columnas]))
        for posicion, columna in enumerate(columnas):
            comparadas += 1
            en_base = math.fsum(fila[posicion] for fila in valores if fila[posicion] is not None)
            if _suma_del_origen(columna, origen.get(nombre, ())) != en_base:
                diferencias.append(f"{nombre}.{columna.nombre}: la suma no coincide")
    return Resultado("Sumas de columnas numéricas", f"{_n(comparadas)} columnas", diferencias)


def _comparar_filas(nombre: str, origen: list, base: list, filas=None) -> list:
    esperadas, en_base = dict(origen), dict(base)
    diferencias = []
    for fila in sorted(set(esperadas) | set(en_base)):
        if filas is not None and fila not in filas:
            continue
        if fila not in en_base:
            diferencias.append(f"{nombre} fila {fila}: falta en la base")
        elif fila not in esperadas:
            diferencias.append(f"{nombre} fila {fila}: sobra en la base")
        else:
            a, b = esperadas[fila], en_base[fila]
            for columna in sorted(set(a) | set(b)):
                if not iguales(a.get(columna, ""), b.get(columna, "")):
                    diferencias.append(f"{nombre} fila {fila} columna {columna}: distinta")
    return diferencias


def _celda_por_celda(origen: dict, base: dict, muestra, semilla) -> Resultado:
    azar = random.Random(semilla)
    diferencias, filas_vistas, celdas_vistas = [], 0, 0
    for nombre in esquema.hojas():
        esperadas, en_base = origen.get(nombre, []), base.get(nombre, [])
        elegidas = None
        if muestra is not None:
            numeros = sorted({f for f, _ in esperadas} | {f for f, _ in en_base})
            elegidas = set(azar.sample(numeros, min(muestra, len(numeros))))
        diferencias += _comparar_filas(nombre, esperadas, en_base, elegidas)
        for fila, celdas in esperadas:
            if elegidas is None or fila in elegidas:
                filas_vistas += 1
                celdas_vistas += len(celdas)
    alcance = "todas las filas" if muestra is None else f"muestra de {muestra} filas por hoja, semilla {semilla}"
    return Resultado("Celda por celda", f"{_n(filas_vistas)} filas y {_n(celdas_vistas)} celdas con dato, {alcance}",
                     diferencias)


def _censo(origen: dict, base: dict, alias: str) -> Resultado:
    nombre = "CAMAS_ESTADO"
    diferencias = _comparar_filas(nombre, origen.get(nombre, []), base.get(nombre, []))
    esperado = sorted(
        (str(celdas.get("ID_CAMA", "")), str(celdas.get(esquema.COLUMNA_EPISODIO, "")))
        for _, celdas in origen.get(nombre, ()))
    en_base = sorted(
        (str(crudo.get("ID_CAMA", cama)), str(crudo.get(esquema.COLUMNA_EPISODIO, episodio)))
        for cama, episodio, crudo in modelo(nombre).objects.using(alias).values_list(
            "ID_CAMA", esquema.COLUMNA_EPISODIO, "x_crudo"))
    if esperado != en_base:
        diferencias.append("la lista cama → episodio no coincide")
    ocupadas = sum(1 for _, episodio in esperado if episodio)
    return Resultado("Censo de camas", f"{len(esperado)} camas, {ocupadas} ocupadas", diferencias)


def _huerfanas(origen: dict, alias: str) -> Resultado:
    esperadas = reglas.huerfanas(origen)
    en_base = set(FilaHuerfana.objects.using(alias).values_list("hoja", "fila", "motivo"))
    diferencias = [f"{h} fila {f}: falta la marca «{m}» en la base" for h, f, m in sorted(esperadas - en_base)]
    diferencias += [f"{h} fila {f}: sobra la marca «{m}» en la base" for h, f, m in sorted(en_base - esperadas)]
    motivos = Counter(m for _, _, m in esperadas)
    detalle = ", ".join(f"{n} {m}" for m, n in sorted(motivos.items())) or "ninguna"
    return Resultado("Huérfanas", detalle, diferencias)


def _propiedades(exportacion: Exportacion, alias: str) -> Resultado:
    esperadas = {c: v for c, v in exportacion.propiedades().items() if esquema.propiedad_se_traslada(c)}
    en_base = dict(PropiedadScript.objects.using(alias).values_list("clave", "valor"))
    distintas = sum(1 for c in set(esperadas) | set(en_base) if esperadas.get(c) != en_base.get(c))
    diferencias = [f"{distintas} propiedad(es) no coinciden"] if distintas else []
    return Resultado("Propiedades del script", f"{len(esperadas)} trasladadas", diferencias)


def _declaradas(exportacion: Exportacion, clases: dict, origen: dict, alias: str) -> list:
    lineas = []
    for nombre in clases["a_trasladar"]:
        leida = exportacion.hoja(nombre)
        fuera, en_desborde = Counter(), 0
        for crudo, desborde in modelo(nombre).objects.using(alias).values_list("x_crudo", "x_desborde"):
            fuera.update(crudo.keys())
            en_desborde += len(desborde)
        if en_desborde:
            lineas.append(f"{nombre}: {en_desborde} texto(s) corto(s) guardado(s) en x_desborde (tope de fila de MariaDB)")
        if fuera:
            detalle = ", ".join(f"{columna} ({n})" for columna, n in sorted(fuera.items()))
            lineas.append(f"{nombre}: celdas fuera del tipo declarado, guardadas tal cual: {detalle}")
        if leida.desconocidas:
            lineas.append(f"{nombre}: columnas que el esquema no conoce, guardadas cifradas: "
                          + ", ".join(leida.desconocidas))
        if leida.faltantes:
            lineas.append(f"{nombre}: columnas del esquema que la hoja no trae: " + ", ".join(leida.faltantes))
        if leida.filas_vacias:
            lineas.append(f"{nombre}: {leida.filas_vacias} fila(s) vacía(s) saltada(s)")
    for nombre, columnas in esquema.EXCLUIDAS.items():
        lineas.append(f"{nombre}: columnas que no se copian (PIN): " + ", ".join(columnas))
    ignoradas = clases["ignoradas"] + clases["deben_estar_vacias"]
    if ignoradas:
        lineas.append("hojas que no se trasladan: " + ", ".join(ignoradas))
    opcionales = [h for h in esquema.HOJAS_OPCIONALES if h not in exportacion.nombres()]
    if opcionales:
        lineas.append("hojas opcionales que la exportación no trae: " + ", ".join(opcionales))
    repetidas = reglas.evoluciones_repetidas(origen)
    if repetidas:
        lineas.append(f"evoluciones: {repetidas} clave(s) (episodio, TURNO_KEY) repetida(s)")
    sin_pasar = sum(1 for c in exportacion.propiedades() if not esquema.propiedad_se_traslada(c))
    if sin_pasar:
        lineas.append(f"propiedades del script que no se trasladan (llaves, secretos, pases): {sin_pasar}")
    lineas.append("indicadores y REM por mes: NO comparados en esta etapa (llegan con las reglas clínicas, etapa 4)")
    return lineas


def comprobar(exportacion: Exportacion, alias: str, ignorar=(), muestra=None, semilla=0) -> Informe:
    clases = clasificar_hojas(exportacion, ignorar)
    origen = {nombre: exportacion.hoja(nombre).filas for nombre in clases["a_trasladar"]}
    base = filas_de_la_base(alias, esquema.hojas())
    resultados = [
        _hojas(exportacion, clases),
        _filas_por_hoja(origen, alias),
        _filas_por_episodio(origen, alias),
        _huella_por_episodio(origen, base),
        _sumas(origen, alias),
        _celda_por_celda(origen, base, muestra, semilla),
        _censo(origen, base, alias),
        _huerfanas(origen, alias),
        _propiedades(exportacion, alias),
    ]
    return Informe(resultados, _declaradas(exportacion, clases, origen, alias))
