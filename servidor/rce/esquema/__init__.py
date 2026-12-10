"""El esquema del RCE-KINE como datos: de aquí salen los modelos, el traslado y las comprobaciones.

`esquema_rce.json` se genera evaluando el `v2/esquema.gs` de Diego (`scripts/rce-extraer-esquema.cjs`); nunca se
edita a mano. `esquema_extra.json` declara las hojas que Diego crea fuera de `esquema.gs` (`MOVIL_*` y
`PAUTAS_APLICADAS`). Lo que este módulo agrega encima son las decisiones de la mudanza: qué columnas llevan
identidad, cuáles no se copian y qué hojas no se trasladan (diseño de la mudanza, 6.2, 6.3 y 9)."""
import hashlib
import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

TIPOS = ("texto", "entero", "decimal", "bool", "fecha", "ts", "uuid", "email", "json")
TIPOS_NUMERICOS = ("entero", "decimal")

# Nombre, RUT y lo que identifica a la persona: se guardan cifrados (6.3). Se nombran hoja por hoja porque
# `NOMBRE` en KINESIOLOGOS o en VENTILADORES no es de un paciente.
# AUDIT_LOG.RESUMEN y ARCHIVO_PACIENTES.DESEGRESO_JSON se cifran enteras (revisión de seguridad del PR #48): Diego
# deja ahí el nombre (LIMPIAR_CAMA_ARCHIVA, COORD_CORRIGE_FICHA), el RUT (COORD_CORRIGE_FICHA), COD_PACIENTE,
# diagnóstico y observaciones (DESEGRESO_RESPALDO) y COD_HOSPITAL (la foto de desegreso). Nadie las busca ni las
# cuenta en la base: se leen enteras por `repo`, que las descifra, así ninguna respuesta cambia.
# ENTREGAS_TURNO.SNAPSHOT_JSON (la entrega emitida, con nombre, edad y diagnóstico de cada ficha) y NOTAS (texto libre
# del kine) se cifran enteras por lo mismo (revisión de seguridad del PR #58); el snapshot queda como texto, así uno
# cortado a 45 000 no es un JSON inválido en la base.
IDENTIDAD = {
    "CAMAS_ESTADO": ("NOMBRE", "RUT", "COD_HOSPITAL"),
    "ARCHIVO_PACIENTES": ("NOMBRE", "RUT", "DESEGRESO_JSON"),
    "AUDIT_LOG": ("RESUMEN",),
    "EVOLUCIONES": ("PAC_NOMBRE",),
    "EVOLUCIONES_ARCHIVO": ("PAC_NOMBRE",),
    "REINTUBACIONES": ("NOMBRE",),
    "IMPORTAR": ("NOMBRE",),
    "MOVIL_REFERENCIA": ("dato",),
    "ENTREGAS_TURNO": ("NOTAS", "SNAPSHOT_JSON"),
}
# Columnas de RUT: además del cifrado llevan una huella con llave para buscar reingresos sin abrir el RUT.
RUT = {"CAMAS_ESTADO": "RUT", "ARCHIVO_PACIENTES": "RUT"}
# Sales y huellas de PIN: no se copian, los PIN se rehacen con el hasher de Django (excepción aprobada).
EXCLUIDAS = {
    "KINESIOLOGOS": ("PIN_SAL", "PIN_HUELLA"),
    "MOVIL_USUARIOS": ("sal", "hashPin"),
}
# Hojas que la exportación puede traer y no se trasladan (excepciones de la tabla de cobertura).
HOJAS_IGNORADAS = ("REM_28", "_llaves_para_rce")
# Cola de reenvío entre proyectos de Apps Script: no se muda, pero tiene que llegar vacía.
HOJAS_QUE_DEBEN_ESTAR_VACIAS = ("MOVIL_PENDIENTES_RCE",)
# «Se revisan y, si están vacías, no se mudan»: pueden faltar en la exportación.
HOJAS_OPCIONALES = ("TURNOS", "IMPORTAR")
# Hojas cuyas filas pertenecen a un episodio del RCE (columna PATIENT_ID).
COLUMNA_EPISODIO = "PATIENT_ID"
HOJAS_EVOLUCION = ("EVOLUCIONES", "EVOLUCIONES_ARCHIVO")
HOJAS_DE_PACIENTES = ("CAMAS_ESTADO", "ARCHIVO_PACIENTES")

# Propiedades del script que son datos y se trasladan; el resto son llaves, secretos, pases o cachés.
PROPIEDADES_EXACTAS = ("MOVIL_EPISODIOS_BORRADOS", "MOVIL_DATOS_EPOCA", "MOVIL_RCE_CORR_DESDE", "MOVIL_REASIGNADOS")
PROPIEDADES_PREFIJOS = ("ASIG_TURNO_",)


@dataclass(frozen=True)
class Columna:
    nombre: str
    tipo: str
    identidad: bool = False
    excluida: bool = False

    @property
    def atributo(self) -> str:
        """Nombre del campo en el modelo: el de la columna, salvo `id` (Django lo reserva para la llave primaria)."""
        return "id_hoja" if self.nombre == "id" else self.nombre


@dataclass(frozen=True)
class Hoja:
    nombre: str
    filas_encabezado: int
    columnas: tuple

    @property
    def fila_nombres(self) -> int:
        """Índice (desde 0) de la fila con los nombres: la 1 si hay un solo encabezado; si no, la 2 (la 1 es el título)."""
        return 0 if self.filas_encabezado == 1 else 1

    @property
    def tabla(self) -> str:
        return "rce_" + self.nombre.lower()

    @property
    def clase(self) -> str:
        return "".join(parte.capitalize() for parte in self.nombre.split("_"))

    def columna(self, nombre: str) -> Columna:
        for columna in self.columnas:
            if columna.nombre == nombre:
                return columna
        raise KeyError(nombre)

    def tiene(self, nombre: str) -> bool:
        return any(c.nombre == nombre for c in self.columnas)

    @property
    def firma(self) -> str:
        """Cambia si cambia cualquier columna de la hoja, su tipo, o si pasa a cifrarse o a no copiarse."""
        texto = json.dumps([(c.nombre, c.tipo, c.identidad, c.excluida) for c in self.columnas])
        return hashlib.sha256(texto.encode("utf-8")).hexdigest()[:16]

    @property
    def columna_rut(self):
        return RUT.get(self.nombre)


def _leer(archivo: str) -> dict:
    return json.loads((Path(__file__).parent / archivo).read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def hojas() -> dict:
    """Todas las hojas con tabla, en el orden del esquema: {nombre: Hoja}."""
    resultado = {}
    for archivo in ("esquema_rce.json", "esquema_extra.json"):
        for nombre, definicion in _leer(archivo)["hojas"].items():
            if nombre in resultado:
                raise ValueError(f"Hoja repetida en el esquema: {nombre}")
            identidad = IDENTIDAD.get(nombre, ())
            excluidas = EXCLUIDAS.get(nombre, ())
            columnas = tuple(
                Columna(col, tipo, identidad=col in identidad, excluida=col in excluidas)
                for col, tipo in definicion["columnas"]
            )
            resultado[nombre] = Hoja(nombre, definicion["filas_encabezado"], columnas)
    return resultado


def hoja(nombre: str) -> Hoja:
    return hojas()[nombre]


def origen() -> dict:
    """De qué commit del repo de Diego salió cada archivo de esquema."""
    return {archivo: _leer(archivo)["commit"] for archivo in ("esquema_rce.json", "esquema_extra.json")}


def propiedad_se_traslada(clave: str) -> bool:
    return clave in PROPIEDADES_EXACTAS or clave.startswith(PROPIEDADES_PREFIJOS)
