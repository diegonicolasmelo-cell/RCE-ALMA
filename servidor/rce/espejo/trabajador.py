"""Vacía la cola del espejo y compara base y planilla (`manage.py rce_espejo`).

Cada fila se escribe ENTERA con lo que la base dice AHORA, en su mismo número: repetirlo da lo mismo y nunca duplica.
Por eso el orden entre filas no importa, y una fila que falla no frena a las demás. Una fila borrada en Django queda en
blanco en la planilla: eliminarla correría los números de las de abajo.

El ciclo de una tanda: (1) se leen las tareas de las filas; (2) después, el estado de esas filas en la base; (3) las
filas en la planilla; (4) se escribe; (5) se relee y (6) se borran solo las tareas leídas en (1). Una escritura que
llega entre medio deja una tarea nueva, que sigue en la cola.

Antes de escribir encima se comprueba que la fila de la planilla esté como Django la dejó o la encontró (huella de
alguna de sus tareas, o ya igual a la base). Si no, es de otro registro o alguien la cambió a mano: no se toca, queda
con su código de error y alguien decide (`--pisar`).

Nada de lo que sale de aquí trae valores: hoja, fila, columna y códigos."""
import fcntl
import os
import re
from collections import Counter
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import timedelta

from django.db import transaction
from django.db.models import Count, Max, Min, Q
from django.utils import timezone

from rce import esquema
from rce.enrutador import ALIAS
from rce.models import DestinoEspejo, TareaEspejo, modelo
from rce.traslado import carga, comprobaciones, lector, planilla
from rce.traslado.filas import celdas_de
from rce.traslado.planilla import ErrorDePlanilla

from . import cola
from .google import ClienteDeEdicion, Encabezado, Libro, SinCupo

VARIABLE_REAL = "RCE_PLANILLA_ID"     # la del lector: siempre la planilla real; aquí solo se compara con ella
VARIABLE_ID, VARIABLE_CREDENCIAL = "RCE_ESPEJO_PLANILLA_ID", "RCE_ESPEJO_CREDENCIAL"
FILAS_POR_TANDA = 100
BYTES_POR_ENVIO = 1_500_000        # Google recomienda no pasar de 2 MB por petición
ESPERA_MAXIMA = timedelta(hours=1)

# Códigos de error de una fila (lo único que se guarda y se muestra).
FILA_AJENA = "FILA_AJENA"                      # la planilla trae ahí algo que Django no escribió ni trasladó
PIN_AJENO = "PIN_AJENO"                        # la fila vacía conserva el PIN de otra persona
ENCABEZADO = "ENCABEZADO"                      # los nombres de columna no son los del esquema
HOJA_NO_EXISTE = "HOJA_NO_EXISTE"
COLUMNA_SIN_LUGAR = "COLUMNA_SIN_LUGAR"        # la base tiene un dato en una columna que la hoja no trae
DATO_SIN_ENCABEZADO = "DATO_SIN_ENCABEZADO"    # la fila trae un dato en una columna sin nombre
BASE_ILEGIBLE = "BASE_ILEGIBLE"                # la fila de hoy no se pudo leer de la base
PREVIA_ILEGIBLE = cola.PREVIA_ILEGIBLE         # la de antes no se pudo leer: no se sabe si la planilla trae la propia
RECHAZADA = "RECHAZADA"                        # Google no acepta esa fila (p. ej. una celda de más de 50.000 letras)
FORMATO_FECHA = "FORMATO_FECHA"                # un número cayó en una celda con formato de fecha: se lee como fecha
NO_QUEDO_IGUAL = "NO_QUEDO_IGUAL"              # se escribió y al releerla no es lo que se mandó


class EspejoOcupado(Exception):
    """Otra corrida del espejo está en curso."""


@dataclass
class Fila:
    """Una fila por copiar: las tareas que se leyeron y lo que la base dice de ella ahora."""
    hoja: str
    numero: int
    tareas: list = field(default_factory=list)
    previas: set = field(default_factory=set)
    celdas: dict = field(default_factory=dict)
    borrada: bool = False           # alguna de esas tareas eliminó el registro que estaba ahí
    con_apuntes: bool = False       # al escribirla hay que borrar también las columnas que el esquema no conoce

    @property
    def clave(self) -> tuple:
        return (self.hoja, self.numero)


@dataclass
class Resumen:
    copiadas: int = 0
    errores: dict = field(default_factory=dict)   # {(hoja, fila): código}
    quedan: int = 0


@contextmanager
def candado(ruta_credencial):
    """Una corrida a la vez, aunque el cron lance otra. El candado es el propio archivo de la credencial: existe
    siempre, es uno por espejo y el sistema lo suelta si el proceso muere."""
    fd = os.open(os.path.expanduser(str(ruta_credencial)), os.O_RDONLY)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise EspejoOcupado() from None
        yield
    finally:
        os.close(fd)


def _tareas():
    return TareaEspejo.objects.using(ALIAS)


def _pendientes(ahora, todas: bool, solo) -> list:
    """[(hoja, fila)] que toca copiar, la más antigua primero. Una fila que falló espera su turno salvo `todas` o
    si después llegó otra escritura suya (puede ser la corrección)."""
    consulta = _tareas()
    if solo is not None:
        consulta = consulta.filter(hoja=solo[0], fila=solo[1])
    grupos = consulta.order_by().values("hoja", "fila").annotate(primera=Min("id"), espera=Max("proximo"),
                                                             nuevas=Count("id", filter=Q(proximo__isnull=True)))
    return [(g["hoja"], g["fila"]) for g in grupos.order_by("primera")
            if todas or g["nuevas"] or g["espera"] <= ahora]


def _leer_base(claves: list) -> tuple:
    """({clave: Fila}, {clave: código}). Primero las tareas y DESPUÉS la base: lo que se lea de la base incluye al menos esas
    escrituras."""
    por_hoja, filas, errores = {}, {}, {}
    for hoja, numero in claves:
        por_hoja.setdefault(hoja, []).append(numero)
    for hoja, numeros in por_hoja.items():
        consulta = _tareas().filter(hoja=hoja, fila__in=numeros)
        for pk, numero, operacion, previa in consulta.values_list("id", "fila", "operacion", "huella_previa"):
            fila = filas.setdefault((hoja, numero), Fila(hoja, numero))
            fila.tareas.append(pk)
            fila.previas.add(previa)
            fila.borrada = fila.borrada or operacion == cola.BORRAR
    for hoja, numeros in por_hoja.items():
        definicion = esquema.hojas().get(hoja)
        if definicion is None:
            errores.update({(hoja, n): HOJA_NO_EXISTE for n in numeros})
            continue
        for objeto in modelo(hoja).objects.using(ALIAS).filter(fila__in=numeros):
            if (hoja, objeto.fila) not in filas:
                continue
            try:
                filas[(hoja, objeto.fila)].celdas = celdas_de(definicion, objeto)
            except Exception:  # noqa: BLE001 — identidad indescifrable o dato dañado: las demás filas siguen
                errores[(hoja, objeto.fila)] = BASE_ILEGIBLE
    return filas, errores


def _revisar(fila: Fila, encabezado: Encabezado, en_planilla: list, pisar: bool) -> "str | None":
    """Código de error si no se puede escribir esa fila; "" si ya está igual; None si hay que escribirla."""
    celdas, con_pin, con_apunte, sin_nombre = encabezado.leer(en_planilla)
    if sin_nombre:
        return DATO_SIN_ENCABEZADO
    actual, encontrada = cola.huella(fila.hoja, fila.celdas), cola.huella(fila.hoja, celdas)
    nueva = cola.FILA_VACIA in fila.previas
    fila.con_apuntes = con_apunte and (fila.borrada or (pisar and nueva))
    if encontrada == actual and not (fila.con_apuntes and actual == cola.FILA_VACIA):
        return ""
    if not pisar:
        if encontrada not in fila.previas and encontrada != actual:
            return PREVIA_ILEGIBLE if cola.ILEGIBLE in fila.previas else FILA_AJENA
        if con_apunte and encontrada == cola.FILA_VACIA and not fila.borrada:
            return FILA_AJENA   # fila en blanco salvo un apunte: quedaría pegado al registro nuevo
    if con_pin and actual != cola.FILA_VACIA and nueva:
        return PIN_AJENO   # fila reutilizada: la persona nueva heredaría el PIN de la anterior
    if any(nombre not in encabezado.nombres for nombre in cola.propias(fila.hoja, fila.celdas)):
        return COLUMNA_SIN_LUGAR
    return None


def _volvio_fecha(fila: Fila, leidas: dict) -> bool:
    """¿Algún número que se mandó se lee de vuelta como fecha? Pasa cuando la celda tiene formato de fecha; al Apps
    Script le pasaría igual. El formato no se cambia solo: lo arregla una persona en la planilla."""
    for nombre, valor in cola.propias(fila.hoja, fila.celdas).items():
        leida = leidas.get(nombre)
        if planilla._es_numero(valor) and isinstance(leida, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", leida):
            return True
    return False


class _Corrida:
    def __init__(self, libro: Libro, ahora, pisar=None):
        self.libro, self.ahora, self.pisar = libro, ahora, pisar
        self.hojas = {}
        self.resumen = Resumen()

    def _fallo(self, fila: Fila, codigo: str) -> None:
        """Anota el error en las tareas que se leyeron y deja la fila esperando cada vez más (hasta una hora). Una tarea
        que llegó después no hereda la espera."""
        tareas = _tareas().filter(pk__in=fila.tareas)
        if codigo == FILA_AJENA:   # lo «ajeno» puede ser lo que el propio espejo escribió: se conserva la causa
            codigo = tareas.filter(error__in=(NO_QUEDO_IGUAL, FORMATO_FECHA)).values_list("error", flat=True).first() \
                or codigo
        self.resumen.errores[fila.clave] = codigo
        intentos = (tareas.aggregate(n=Max("intentos"))["n"] or 0) + 1
        espera = min(ESPERA_MAXIMA, timedelta(minutes=2 ** min(intentos, 10)))
        tareas.update(intentos=intentos, error=codigo, proximo=self.ahora + espera)

    def _listas(self, filas: list) -> None:
        tareas = [pk for fila in filas for pk in fila.tareas]
        for i in range(0, len(tareas), 500):
            _tareas().filter(pk__in=tareas[i:i + 500]).delete()
        self.resumen.copiadas += len(filas)
        if filas:
            DestinoEspejo.objects.using(ALIAS).update_or_create(id=1, defaults={
                "planilla_id": self.libro.planilla_id, "titulo": self.libro.titulo[:200], "confirmado": timezone.now()})

    def tanda(self, claves: list) -> None:
        filas, errores = _leer_base(claves)
        posibles = []
        for fila in filas.values():
            if fila.clave in errores:
                continue
            if fila.hoja in self.hojas:
                posibles.append(fila)
            else:
                errores[fila.clave] = HOJA_NO_EXISTE
        encabezados, en_planilla = self._leer_planilla(posibles)
        por_escribir, iguales = [], []
        for fila in posibles:
            encabezado = encabezados[fila.hoja]
            if not encabezado.calza:
                errores[fila.clave] = ENCABEZADO
                continue
            codigo = _revisar(fila, encabezado, en_planilla.get(fila.clave, []), self.pisar == fila.clave)
            if codigo:
                errores[fila.clave] = codigo
            else:
                (por_escribir if codigo is None else iguales).append(fila)
        self._listas(iguales)
        for clave, codigo in errores.items():
            if clave in filas:
                self._fallo(filas[clave], codigo)
        if por_escribir:
            self._escribir(por_escribir, encabezados)

    def _leer_planilla(self, filas: list) -> tuple:
        nombres = {fila.hoja for fila in filas}
        renglon = {h: esquema.hoja(h).fila_nombres + 1 for h in nombres}
        pedidas = [(h, n) for h, n in renglon.items() if n <= self.hojas[h].filas_fisicas]
        # Pedir una fila que la hoja todavía no tiene es un error para Google: no se pide, está vacía.
        pedidas += [f.clave for f in filas if f.numero <= self.hojas[f.hoja].filas_fisicas]
        leidas = self.libro.leer_filas(pedidas)
        return {h: Encabezado(esquema.hoja(h), leidas.get((h, n), [])) for h, n in renglon.items()}, leidas

    def _escribir(self, filas: list, encabezados: dict) -> None:
        """Manda las filas en un batchUpdate. Si Google rechaza el lote (400 o 413) no entró nada: se parte en dos
        hasta encontrar la fila culpable, y las demás pasan."""
        cuerpo, quedan = self.libro.cuerpo(
            [(self.hojas[f.hoja], encabezados[f.hoja], f.numero, f.celdas, f.con_apuntes)
             for f in filas])
        if len(cuerpo) <= BYTES_POR_ENVIO or len(filas) == 1:
            try:
                self.libro.enviar(cuerpo)
            except ErrorDePlanilla as error:
                if error.codigo not in (400, 413):
                    raise
                if len(filas) == 1:
                    self._fallo(filas[0], RECHAZADA)
                    return
            else:
                for hoja, total in quedan.items():
                    self.hojas[hoja].filas_fisicas = total
                self._confirmar(filas)
                return
        mitad = len(filas) // 2
        self._escribir(filas[:mitad], encabezados)
        self._escribir(filas[mitad:], encabezados)

    def _confirmar(self, filas: list) -> None:
        encabezados, en_planilla = self._leer_planilla(filas)
        bien = []
        for fila in filas:
            celdas, *_ = encabezados[fila.hoja].leer(en_planilla.get(fila.clave, []))
            if cola.huella(fila.hoja, celdas) == cola.huella(fila.hoja, fila.celdas):
                bien.append(fila)
            else:
                self._fallo(fila, FORMATO_FECHA if _volvio_fecha(fila, celdas) else NO_QUEDO_IGUAL)
        self._listas(bien)


def copiar(libro: Libro, ahora, todas: bool = False, pisar: "tuple | None" = None) -> Resumen:
    """Vacía la cola hasta el tope de peticiones. Un error general (red, permiso, cupo de Google) corta la corrida sin
    culpar a ninguna fila: las tareas quedan como estaban."""
    anterior = destino()
    if anterior is not None and anterior.planilla_id != libro.planilla_id:
        raise ErrorDePlanilla(
            f"El espejo apunta a otra planilla ({fin(libro.planilla_id)}) que la de su última escritura confirmada "
            f"({fin(anterior.planilla_id)}): no se escribe nada. Si la anterior era la del ensayo, primero "
            "--descartar-ensayo; si no, revisa " + VARIABLE_ID + ".")
    claves = _pendientes(ahora, todas or pisar is not None, pisar)
    corrida = _Corrida(libro, ahora, pisar)
    if claves:
        try:
            corrida.hojas = libro.hojas()
            for i in range(0, len(claves), FILAS_POR_TANDA):
                corrida.tanda(claves[i:i + FILAS_POR_TANDA])
        except SinCupo:
            pass
    corrida.resumen.quedan = _tareas().order_by().values("hoja", "fila").distinct().count()
    return corrida.resumen


def destino() -> "DestinoEspejo | None":
    return DestinoEspejo.objects.using(ALIAS).filter(id=1).first()


def fin(planilla_id: str) -> str:
    """El id de una planilla, reconocible sin mostrarlo entero."""
    return "…" + planilla_id[-6:]


def _ids(entorno) -> tuple:
    return tuple((entorno.get(v) or "").strip() for v in (VARIABLE_ID, VARIABLE_REAL))


def contra_la_real(entorno) -> tuple:
    """(¿el espejo apunta a la planilla real?, cómo decirlo)."""
    propio, real = _ids(entorno)
    if not propio:
        return False, f"{VARIABLE_ID} está vacía"
    if not real:
        return False, f"{VARIABLE_REAL} está vacía: no se puede saber si es la real"
    return propio == real, f"la misma de {VARIABLE_REAL}" if propio == real else f"NO es la de {VARIABLE_REAL}"


def descartar_ensayo(entorno, confirmacion: str) -> int:
    """Borra la cola y el destino que dejó un ensayo. Devuelve cuántas tareas borró. Se niega si algo indica que la cola
    es la real: el espejo está encendido (todavía entran escrituras), el destino de ahora o el de la última escritura
    es la planilla real, o no se puede saber (falta la variable, o nunca se confirmó una escritura)."""
    propio, real = _ids(entorno)
    anterior = destino()
    if cola.encendido():
        motivo = "el espejo está encendido y siguen entrando escrituras: apágalo (RCE_ESPEJO) y reinicia la app"
    elif not propio or not real:
        motivo = f"faltan {VARIABLE_ID} o {VARIABLE_REAL}: no se puede saber si la cola es la real"
    elif real in (propio, anterior.planilla_id if anterior else ""):
        motivo = "el destino es la planilla real"
    elif anterior is None:
        motivo = "el espejo nunca confirmó una escritura: nada dice que esta cola sea de un ensayo"
    elif anterior.planilla_id != propio:
        motivo = "el destino cambió desde la última escritura confirmada"
    elif confirmacion != propio[-6:]:
        motivo = "la confirmación no es el final del id de la planilla del ensayo"
    else:
        with transaction.atomic(using=ALIAS):
            borradas, _ = _tareas().delete()
            DestinoEspejo.objects.using(ALIAS).all().delete()
        return borradas
    raise ErrorDePlanilla(f"No se descarta la cola: {motivo}.")


@dataclass
class Estado:
    tareas: int
    filas: int
    mas_vieja: "object | None"      # datetime
    con_error: list                 # [(hoja, fila, código, intentos)]


def estado() -> Estado:
    grupos = list(_tareas().order_by().values("hoja", "fila").annotate(
        vieja=Min("creado"), codigo=Max("error"), n=Max("intentos")).order_by("hoja", "fila"))
    return Estado(tareas=_tareas().count(), filas=len(grupos), mas_vieja=min((g["vieja"] for g in grupos), default=None),
                  con_error=[(g["hoja"], g["fila"], g["codigo"], g["n"]) for g in grupos if g["codigo"]])


@dataclass
class Comparacion:
    titulo: str = ""
    filas: int = 0
    diferencias: list = field(default_factory=list)
    en_blanco: list = field(default_factory=list)   # [(hoja, fila, qué le queda)] al medio de los datos


def _en_blanco(definicion: esquema.Hoja, encabezado: Encabezado, valores: list) -> list:
    """Las filas sin ningún dato del esquema que tienen algo más abajo. Diego las leería como un registro vacío."""
    blancas, ultima = [], 0
    for numero, celdas in enumerate(valores, start=1):
        if numero <= definicion.filas_encabezado:
            continue
        propias, con_pin, con_apunte, _ = encabezado.leer(celdas)
        if propias:
            ultima = numero
            continue
        queda = " y ".join([t for t, hay in (("PIN", con_pin), ("un apunte", con_apunte)) if hay])
        blancas.append((definicion.nombre, numero, queda))
        if queda:
            ultima = numero
    return [b for b in blancas if b[1] <= ultima]


def comparar(libro: Libro) -> Comparacion:
    """Toda la base contra toda la planilla, celda por celda, con el mismo lector y
    la misma comparación del traslado. Todo en memoria: nada se escribe a disco. Las columnas que
    el esquema no conoce no se comparan: el espejo no las copia."""
    titulos = libro.hojas()
    resultado = Comparacion(titulo=libro.titulo)
    diferencias, cliente, planilla_id = resultado.diferencias, libro.cliente, libro.planilla_id
    for nombre, definicion in esquema.hojas().items():
        base = [(fila, cola.propias(nombre, celdas))
                for fila, celdas in carga.filas_de_la_base(ALIAS, [nombre])[nombre]]
        resultado.filas += len(base)
        if nombre not in titulos:
            if base:
                diferencias.append(f"{nombre}: la planilla no tiene esta hoja y la base tiene {len(base)} fila(s)")
            continue
        serie = planilla._valores(cliente, planilla_id, nombre, "SERIAL_NUMBER")
        texto = planilla._valores(cliente, planilla_id, nombre, "FORMATTED_STRING")
        valores, *_ = planilla.juntar_lecturas(nombre, serie, texto)
        try:
            leida = lector.interpretar(nombre, valores)
        except lector.ErrorDeExportacion as error:
            diferencias.append(str(error))
            continue
        encabezado = Encabezado(definicion, leida.encabezados)
        resultado.en_blanco += _en_blanco(definicion, encabezado, valores)
        if not encabezado.calza:
            diferencias.append(f"{nombre}: el encabezado no es el del esquema")
        en_hoja = [(fila, cola.propias(nombre, celdas)) for fila, celdas in leida.filas]
        diferencias += comprobaciones._comparar_filas(nombre, [f for f in en_hoja if f[1]], [f for f in base if f[1]])
    return resultado


def abrir(entorno, transporte=None, espera=None, prohibidas=None, lectura: bool = False) -> tuple:
    """(cliente, id de la planilla, ruta de la credencial) con las variables PROPIAS del espejo: nunca cae en las del
    lector. `lectura` pide el permiso de solo lectura (para comparar no hace falta más)."""
    planilla_id = (entorno.get(VARIABLE_ID) or "").strip()
    ruta = (entorno.get(VARIABLE_CREDENCIAL) or "").strip()
    if not planilla_id or not ruta:
        raise ErrorDePlanilla(f"Faltan {VARIABLE_ID} o {VARIABLE_CREDENCIAL}: el espejo no usa las variables del lector.")
    if not planilla.id_valido(planilla_id):
        raise ErrorDePlanilla(f"{VARIABLE_ID} no tiene la forma de un id de planilla de Google.")
    zonas = planilla.zonas_prohibidas() if prohibidas is None else prohibidas
    credencial = planilla.leer_credencial(ruta, zonas, VARIABLE_CREDENCIAL)
    clase = planilla._Cliente if lectura else ClienteDeEdicion
    cliente = clase(credencial, transporte or planilla.transporte_por_defecto, espera or planilla.esperar)
    return cliente, planilla_id, ruta


def por_codigo(errores: dict) -> str:
    return ", ".join(f"{codigo} {n}" for codigo, n in sorted(Counter(errores.values()).items()))
