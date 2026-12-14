"""Modelo de datos del RCE-KINE: **una tabla por hoja y una columna por columna**, con los nombres del esquema
de Diego (diseño de la mudanza, 6.2). Las clases no se escriben a mano: se arman desde `rce/esquema/`, así una
columna nueva de Diego es regenerar el esquema y una migración, no 1.200 líneas que mantener.

Cada tabla es un espejo de su hoja:

- `fila`: número de fila en la planilla (llave primaria; conserva el orden de la hoja).
- una columna por cada columna de la hoja, con su tipo (ver `_campo`).
- `x_crudo`: {columna: celda original} de las celdas que no calzan con el tipo declarado. La columna queda vacía
  y aquí se guarda lo que venía: no se pierde ni se «arregla» nada al trasladar.
- `x_desborde`: {columna: celda} de los textos cortos que no cupieron dentro de la fila. InnoDB (MariaDB) guarda
  dentro de la fila todo texto de hasta 40 bytes y la fila no puede pasar de 8.126: una evolución con casi todas
  sus 396 columnas llenas de textos de 21 a 40 bytes no entra. En ese caso (raro) los textos que sobran se guardan
  aquí, sin pérdida, y el informe los cuenta. Ver `rce/traslado/filas.py`.
- `x_extras`: columnas que la planilla trae y el esquema no conoce, cifradas (no se sabe qué traen).
- `x_huella`: huella con llave de la fila tal como venía, para saltar las que no cambiaron.
- `x_huella_rut` (solo donde hay RUT): huella con llave del RUT normalizado.

Las columnas de identidad (`rce.esquema.IDENTIDAD`) guardan el texto cifrado. Diferencias D1 a D4 del diseño: no
aplicadas (no están aprobadas); este modelo es la variante «se copia la planilla tal cual»."""
from django.db import models

from . import esquema


def _campo(columna: esquema.Columna) -> models.Field:
    opciones = {"db_column": columna.nombre}
    if columna.identidad or columna.tipo in ("texto", "uuid", "email"):
        # uuid y email quedan como texto: hay episodios provisorios (`rce-<pid>`) y correos históricos que no
        # pasarían la validación, y aquí manda la fidelidad.
        return models.TextField(blank=True, default="", **opciones)
    if columna.tipo == "entero":
        return models.BigIntegerField(null=True, blank=True, **opciones)
    if columna.tipo == "decimal":
        return models.FloatField(null=True, blank=True, **opciones)  # los números de la planilla son de punto flotante
    if columna.tipo == "bool":
        return models.BooleanField(null=True, blank=True, **opciones)
    if columna.tipo == "fecha":
        return models.DateField(null=True, blank=True, **opciones)
    if columna.tipo == "ts":
        return models.DateTimeField(null=True, blank=True, **opciones)
    if columna.tipo == "json":
        return models.JSONField(null=True, blank=True, **opciones)
    raise ValueError(f"Tipo de columna desconocido: {columna.tipo}")


def _modelo_de(hoja: esquema.Hoja) -> type:
    atributos = {
        "__module__": __name__,
        "__doc__": f"Hoja {hoja.nombre} del RCE-KINE ({len(hoja.columnas)} columnas). Generada desde rce/esquema/.",
        "HOJA": hoja.nombre,
        "fila": models.PositiveIntegerField(primary_key=True),
        "x_crudo": models.JSONField(default=dict, blank=True),
        "x_desborde": models.JSONField(default=dict, blank=True),
        "x_extras": models.TextField(blank=True, default=""),
        "x_huella": models.CharField(max_length=64, blank=True, default=""),
        "Meta": type("Meta", (), {"db_table": hoja.tabla, "ordering": ["fila"]}),
    }
    if hoja.columna_rut:
        atributos["x_huella_rut"] = models.CharField(max_length=64, blank=True, default="", db_index=True)
    for columna in hoja.columnas:
        atributos[columna.atributo] = _campo(columna)
    return type(hoja.clase, (models.Model,), atributos)


# {nombre de hoja: clase del modelo}. También quedan como atributos del módulo (rce.models.Evoluciones, …).
MODELOS = {}
for _hoja in esquema.hojas().values():
    MODELOS[_hoja.nombre] = _modelo_de(_hoja)
    globals()[_hoja.clase] = MODELOS[_hoja.nombre]


def modelo(hoja: str) -> type:
    return MODELOS[hoja]


class PropiedadScript(models.Model):
    """Lo que hoy vive en Propiedades del script y es dato (turnos asignados, episodios borrados, época de los
    teléfonos…): la «tabla de configuración protegida» de 6.2. Llaves, secretos, pases y cachés no entran.
    La lee y escribe `rce.logica.config` (etapa 4); `actualizado` queda vacío en lo que llega por el traslado."""
    clave = models.CharField(primary_key=True, max_length=200)
    valor = models.TextField(blank=True, default="")
    actualizado = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "rce_x_propiedad_script"


class Candado(models.Model):
    """Una fila por candado con nombre (`rce.logica.candado`): reemplaza al LockService de Apps Script. Quien la
    toma con SELECT … FOR UPDATE serializa a los demás hasta que termina su transacción. Sin datos."""
    nombre = models.CharField(primary_key=True, max_length=100)

    class Meta:
        db_table = "rce_x_candado"


class FilaHuerfana(models.Model):
    """Filas que se trasladan tal cual pero quedan marcadas para que coordinación las resuelva (6.2): evoluciones
    sin episodio, episodios que no están en camas ni en el archivo, episodios provisorios del celular y pacientes
    «Sin nombre». No se inventa a qué episodio pertenecen. Se recalcula en cada traslado."""
    SIN_EPISODIO = "sin_episodio"
    EPISODIO_DESCONOCIDO = "episodio_desconocido"
    EPISODIO_PROVISORIO = "episodio_provisorio"
    SIN_NOMBRE = "sin_nombre"

    hoja = models.CharField(max_length=40)
    fila = models.PositiveIntegerField()
    motivo = models.CharField(max_length=32)

    class Meta:
        db_table = "rce_x_fila_huerfana"
        constraints = [models.UniqueConstraint(fields=["hoja", "fila", "motivo"], name="rce_huerfana_hoja_fila_motivo")]


class CorridaTraslado(models.Model):
    """Bitácora de cada traslado: cuándo, desde qué exportación y cuántas filas por hoja. Sin datos de pacientes."""
    inicio = models.DateTimeField()
    fin = models.DateTimeField(null=True, blank=True)
    origen = models.CharField(max_length=200, blank=True, default="")
    generado_en = models.CharField(max_length=40, blank=True, default="")
    resumen = models.JSONField(default=dict, blank=True)

    class Meta:
        db_table = "rce_x_corrida_traslado"


class EquipoEnDjango(models.Model):
    """La marca permanente del corte: «el equipo ya trabaja aquí» (una fila, id 1). Con ella no se vuelve a trasladar la
    planilla encima (`rce/traslado/bloqueo.py`). La pone `rce_equipo_en_django --marcar`; ningún comando la quita."""
    desde = models.DateTimeField()

    class Meta:
        db_table = "rce_x_equipo_en_django"


class RegistroAcceso(models.Model):
    """Registro de accesos a datos con nombre o RUT (6.3): una fila por petición que los entrega, con quién, cuándo,
    desde dónde y qué episodios. La tabla nace en la etapa 2; las pantallas que la llenan llegan con el contrato."""
    en = models.DateTimeField()
    quien = models.CharField(max_length=254)
    desde = models.CharField(max_length=64, blank=True, default="")
    accion = models.CharField(max_length=64)
    episodios = models.JSONField(default=list, blank=True)

    class Meta:
        db_table = "rce_x_registro_acceso"
        indexes = [models.Index(fields=["en"], name="rce_acceso_en")]


class BitacoraRepuesto(models.Model):
    """El cuaderno de repuesto (`rce/logica/repuesto.py`): la línea de bitácora que su tabla no dejó escribir, en la misma
    transacción del cambio. Simple a propósito: una llave automática y la línea entera cifrada en un texto. Vacía en lo
    normal; `traspasada_a` es la llave de la fila que ya la copió, mientras se comprueba antes de borrarla de aquí; `intentos`,
    cuántas veces no se dejó traspasar ella sola (las que fallan van al final)."""
    destino = models.CharField(max_length=20)
    creado = models.DateTimeField()
    linea = models.TextField()
    traspasada_a = models.BigIntegerField(null=True)
    intentos = models.PositiveIntegerField(default=0)

    class Meta:
        db_table = "rce_x_bitacora_repuesto"
        ordering = ["id"]


class PendienteRce(models.Model):
    """La cola MOVIL_PENDIENTES_RCE de svc_movil.gs (`id | creado | json`): ítems del celular que el RCE todavía no
    confirmó. Vive en la base clínica porque guarda registros clínicos y se escribe en la misma transacción que el resto.
    No se traslada: al corte tiene que llegar vacía (esquema.HOJAS_QUE_DEBEN_ESTAR_VACIAS). La usa movil/enlace.py."""
    id_item = models.CharField(max_length=200, unique=True)
    creado = models.CharField(max_length=40)
    json = models.TextField()
    # Quién lo subió y si lo respaldaba su sesión (rce.logica.autoria): puede entregarlo al RCE la petición de otra persona.
    subio = models.CharField(max_length=254, null=True)
    con_sesion = models.BooleanField(null=True)

    class Meta:
        db_table = "rce_x_pendiente_rce"
        ordering = ["id"]


class EgresoAplicado(models.Model):
    """Un EGRESO del lote del celular que ya dio el alta, anotado en su misma transacción. KAPTUS_EVENTOS no guarda los
    egresos (como en Diego), así que sin esto un reenvío no se reconoce y repetiría un alta que Coordinación deshizo.
    Lleva la hora porque la app reusa el id (`alta-<episodio>`), y el episodio para saber si después lo desegresaron."""
    id_item = models.CharField(max_length=64)
    hora_toma = models.CharField(max_length=16)
    patient_id = models.CharField(max_length=200)
    en = models.DateTimeField()

    class Meta:
        db_table = "rce_x_egreso_aplicado"
        constraints = [models.UniqueConstraint(fields=["id_item", "hora_toma"], name="rce_egreso_id_hora")]


class TareaEspejo(models.Model):
    """Cola del espejo hacia la planilla (`rce/espejo/`): una fila por cada escritura de una hoja, creada en su misma
    transacción, solo con `RCE_ESPEJO` encendido. Sin datos clínicos: apunta a la fila y guarda la huella con llave de
    cómo estaba antes. `error` es un código, nunca un valor de celda ni un mensaje de Google."""
    hoja = models.CharField(max_length=40)
    fila = models.PositiveIntegerField()
    operacion = models.CharField(max_length=10)
    creado = models.DateTimeField()
    huella_previa = models.CharField(max_length=64, blank=True, default="")
    intentos = models.PositiveIntegerField(default=0)
    proximo = models.DateTimeField(null=True, blank=True)
    error = models.CharField(max_length=32, blank=True, default="")

    class Meta:
        db_table = "rce_x_tarea_espejo"
        ordering = ["id"]
        indexes = [models.Index(fields=["hoja", "fila"], name="rce_espejo_hoja_fila")]


class DestinoEspejo(models.Model):
    """A qué planilla fue la última escritura confirmada del espejo (una sola fila, id 1). Con ella `--estado` sabe sin
    red si el destino cambió, y el trabajador se niega a seguir en otra planilla con la misma cola."""
    planilla_id = models.CharField(max_length=200)
    titulo = models.CharField(max_length=200, blank=True, default="")
    confirmado = models.DateTimeField()

    class Meta:
        db_table = "rce_x_destino_espejo"
