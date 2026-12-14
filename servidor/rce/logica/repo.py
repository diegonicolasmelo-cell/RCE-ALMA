"""Las hojas del RCE como las ve el código de Diego: filas de «celdas de la planilla» ({columna: celda}).

Porta lo que usa el contrato de `repo.gs` (`repoLeerTodos`, `repoBuscarFila`, `repoBuscarPorId`, `repoInsertar`,
`repoActualizar`, `repoUpsert`, `repoEliminarDonde`) sobre las tablas de `rce.models`. La conversión celda ⇄
columna es la del traslado (`rce/traslado/filas.py`: `campos_de` y `celdas_de`), así una fila escrita aquí queda
igual que una trasladada (`x_crudo`, `x_desborde`, `x_extras`, `x_huella`, cifrado de identidad y huella del RUT) y
se lee de vuelta tal como se escribió.

Reglas de Diego que se conservan:
- buscar compara `String(celda).trim() === String(valor).trim()` y se queda con la PRIMERA fila (`repoBuscarFila`);
- actualizar cambia solo las columnas que la hoja conoce y un `None` deja la celda vacía;
- upsert reescribe la fila entera con lo que se le da (lo que falta queda vacío), como `repoUpsertEnFila`;
- insertar agrega al final (número de fila = la última + 1).

Toda escritura de una hoja pasa por `insertar`, `escribir_fila` o `borrar_filas`. Con `RCE_ESPEJO` encendido cada una
deja además su tarea para el espejo hacia la planilla (`rce/espejo/`), en la misma transacción: si la tarea no queda,
la escritura tampoco. Apagado no cambia nada. `rce/pruebas/test_espejo_cola.py` vigila que nadie más escriba hojas."""
from django.db import IntegrityError, transaction

from rce import esquema
from rce.enrutador import ALIAS
from rce.espejo import cola
from rce.models import modelo
from rce.traslado.conversion import a_celda
from rce.traslado.filas import campos_de, celdas_de

from . import js

_REINTENTOS = 5


def _tabla(hoja: str):
    return modelo(hoja).objects.using(ALIAS)


def _clave(celda) -> str:
    return js.recortar(js.texto(celda))


def leer(hoja: str) -> list:
    """Todas las filas, en el orden de la planilla."""
    definicion = esquema.hoja(hoja)
    return [celdas_de(definicion, objeto) for objeto in _tabla(hoja).order_by("fila")]


def leer_con_fila(hoja: str) -> list:
    """[(número de fila, celdas)] en el orden de la planilla."""
    definicion = esquema.hoja(hoja)
    return [(objeto.fila, celdas_de(definicion, objeto)) for objeto in _tabla(hoja).order_by("fila")]


def columna(hoja: str, nombre: str) -> list:
    """[(número de fila, celda)] de una sola columna (sin bajar ni descifrar el resto de la fila)."""
    col = esquema.hoja(hoja).columna(nombre)
    if col.excluida:
        raise KeyError(f"{hoja}.{nombre} no se copia a la base")
    filas = _tabla(hoja).order_by("fila").values_list("fila", col.atributo, "x_crudo", "x_desborde")
    return [(fila, desborde[nombre] if nombre in desborde else a_celda(col, valor, crudo))
            for fila, valor, crudo, desborde in filas]


def leer_columnas(hoja: str, nombres, *, filtro=None, filas=None) -> list:
    """[(número de fila, {columna: celda})] con solo esas columnas (las de identidad, descifradas), en el orden de la
    planilla. `filtro` es un Q de Django sobre los campos del modelo (la base filtra); `filas`, números de fila.
    Sirve para recorrer una tabla grande sin bajar ni descifrar las filas enteras."""
    definicion = esquema.hoja(hoja)
    cols = [definicion.columna(n) for n in nombres]
    if any(c.excluida for c in cols):
        raise KeyError(f"{hoja}: hay columnas que no se copian a la base")
    consulta = _tabla(hoja).order_by("fila")
    if filtro is not None:
        consulta = consulta.filter(filtro)
    if filas is not None:
        consulta = consulta.filter(fila__in=list(set(filas)))
    salida = []
    for fila, *valores, crudo, desborde in consulta.values_list("fila", *[c.atributo for c in cols], "x_crudo",
                                                                 "x_desborde"):
        salida.append((fila, {c.nombre: desborde[c.nombre] if c.nombre in desborde else a_celda(c, valor, crudo)
                              for c, valor in zip(cols, valores)}))
    return salida


def ultimas(hoja: str, maximo: int, *, filtro=None) -> list:
    """Las últimas `maximo` filas (lo nuevo está abajo), en el orden de la planilla, como `mau_ultimas_` de Diego.
    `filtro`: un Q de Django sobre los campos del modelo."""
    definicion = esquema.hoja(hoja)
    consulta = _tabla(hoja) if filtro is None else _tabla(hoja).filter(filtro)
    objetos = list(consulta.order_by("-fila")[:maximo])
    return [celdas_de(definicion, objeto) for objeto in reversed(objetos)]


def leer_filas(hoja: str, filas) -> dict:
    """{número de fila: celdas} de esas filas (enteras), de a 500 por consulta (SQLite limita los parámetros)."""
    definicion = esquema.hoja(hoja)
    numeros = sorted(set(filas))
    salida = {}
    for i in range(0, len(numeros), 500):
        for objeto in _tabla(hoja).filter(fila__in=numeros[i:i + 500]):
            salida[objeto.fila] = celdas_de(definicion, objeto)
    return salida


def buscar_fila(hoja: str, columna_id: str, valor) -> "int | None":
    """repoBuscarFila: número de la primera fila cuya celda, como texto y sin espacios, es igual a `valor`."""
    buscado = _clave(valor)
    for fila, celda in columna(hoja, columna_id):
        if _clave(celda) == buscado:
            return fila
    return None


def leer_fila(hoja: str, fila: int) -> "dict | None":
    objeto = _tabla(hoja).filter(fila=fila).first()
    return None if objeto is None else celdas_de(esquema.hoja(hoja), objeto)


def como_queda(hoja: str, celdas: dict) -> dict:
    """Cómo se leerán de vuelta estas celdas una vez escritas (sin escribirlas)."""
    definicion = esquema.hoja(hoja)
    return celdas_de(definicion, modelo(hoja)(**campos_de(definicion, celdas)))


def buscar(hoja: str, columna_id: str, valor) -> "dict | None":
    """repoBuscarPorId: las celdas de la primera fila que calza, o None."""
    fila = buscar_fila(hoja, columna_id, valor)
    return None if fila is None else leer_fila(hoja, fila)


def _siguiente_fila(hoja: str) -> int:
    ultima = _tabla(hoja).order_by("-fila").values_list("fila", flat=True).first()
    return (ultima or esquema.hoja(hoja).filas_encabezado) + 1


def insertar(hoja: str, celdas: dict) -> int:
    """repoInsertar: agrega una fila al final. Devuelve su número de fila.

    Dos escritores a la vez pueden elegir el mismo número: la llave primaria lo impide y se reintenta con el
    siguiente (cada intento en su punto de guardado, así un choque no deshace la transacción de quien llama)."""
    Modelo = modelo(hoja)
    campos = campos_de(esquema.hoja(hoja), celdas)
    for intento in range(_REINTENTOS):
        fila = _siguiente_fila(hoja)
        try:
            with transaction.atomic(using=ALIAS):
                Modelo(fila=fila, **campos).save(using=ALIAS, force_insert=True)
                if cola.encendido():
                    cola.encolar(hoja, {fila: cola.FILA_VACIA}, cola.INSERTAR)
            return fila
        except IntegrityError:
            if intento == _REINTENTOS - 1:
                raise
    raise AssertionError("inalcanzable")


def escribir_fila(hoja: str, fila: int, celdas: dict) -> None:
    """Reescribe una fila ya existente con estas celdas (lo que falta queda vacío)."""
    Modelo = modelo(hoja)
    campos = campos_de(esquema.hoja(hoja), celdas)
    if not cola.encendido():
        Modelo(fila=fila, **campos).save(using=ALIAS, force_update=True)
        return
    with transaction.atomic(using=ALIAS):   # quien llama puede no tener transacción: la fila y su tarea van juntas
        previas = _huellas_previas(hoja, [fila])
        Modelo(fila=fila, **campos).save(using=ALIAS, force_update=True)
        cola.encolar(hoja, previas, cola.ESCRIBIR)


def _huellas_previas(hoja: str, filas) -> dict:
    """{fila: huella para el espejo} de esas filas, tomándolas: otro escritor espera y ve lo que quede aquí."""
    definicion = esquema.hoja(hoja)
    numeros = sorted(set(filas))
    previas = {}
    for i in range(0, len(numeros), 500):
        for objeto in _tabla(hoja).select_for_update().filter(fila__in=numeros[i:i + 500]):
            try:
                previas[objeto.fila] = cola.huella(hoja, celdas_de(definicion, objeto))
            except Exception:  # noqa: BLE001 — el espejo no puede frenar una escritura que apagado funciona
                previas[objeto.fila] = cola.ILEGIBLE
    return previas


def actualizar(hoja: str, columna_id: str, valor_id, cambios: dict) -> bool:
    """repoActualizar: cambia algunas columnas de la primera fila que calza. False si no hay ninguna."""
    fila = buscar_fila(hoja, columna_id, valor_id)
    if fila is None:
        return False
    definicion = esquema.hoja(hoja)
    celdas = leer_fila(hoja, fila)
    for nombre, valor in cambios.items():
        if definicion.tiene(nombre):
            celdas[nombre] = "" if valor is None else valor
    escribir_fila(hoja, fila, celdas)
    return True


def upsert(hoja: str, columna_id: str, celdas: dict) -> str:
    """repoUpsert: si hay una fila con ese id la reescribe entera; si no, la agrega. 'actualizar' | 'crear'."""
    fila = buscar_fila(hoja, columna_id, celdas.get(columna_id, ""))
    if fila is None:
        insertar(hoja, celdas)
        return "crear"
    escribir_fila(hoja, fila, celdas)
    return "actualizar"


def borrar_filas(hoja: str, filas) -> int:
    """Borra filas por número (las demás no se renumeran: el orden se conserva). Devuelve cuántas borró."""
    filas = list(set(filas))
    if not cola.encendido():
        borradas, _ = _tabla(hoja).filter(fila__in=filas).delete()
        return borradas
    with transaction.atomic(using=ALIAS):
        previas = _huellas_previas(hoja, filas)
        borradas, _ = _tabla(hoja).filter(fila__in=filas).delete()
        cola.encolar(hoja, previas, cola.BORRAR)
    return borradas


def borrar(hoja: str, columna_id: str, valor_id) -> int:
    """Borra TODAS las filas cuya celda calza (como `repoEliminarDonde` con esa condición). Devuelve cuántas."""
    buscado = _clave(valor_id)
    return borrar_filas(hoja, [fila for fila, celda in columna(hoja, columna_id) if _clave(celda) == buscado])
