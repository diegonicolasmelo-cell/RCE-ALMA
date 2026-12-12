"""La cola del espejo: qué filas hay que copiar a la planilla. Solo apunta a la fila (hoja y número); lo que se copia
se lee de la base al momento de escribir.

Una tarea por escritura, sin fundirlas: quien escribe solo hace INSERT (no se disputa ninguna fila de la cola) y el
trabajador borra exactamente las tareas que alcanzó a leer, así una escritura que llega entremedio nunca se pierde.

Cada tarea guarda además la huella con llave (HMAC, como `x_huella`) de la fila ANTES de la escritura. Con ella el
trabajador reconoce si la fila de la planilla es la que Django cree o ya es de otro registro. Si esa fila no se puede
leer (identidad indescifrable), la escritura clínica sigue igual y la tarea nace marcada `PREVIA_ILEGIBLE`."""
from django.conf import settings
from django.db import connections
from django.utils import timezone

from rce import esquema
from rce.enrutador import ALIAS
from rce.models import TareaEspejo
from rce.traslado.conversion import es_vacia, huella_de_fila

INSERTAR, ESCRIBIR, BORRAR = "insertar", "escribir", "borrar"
FILA_VACIA = ""   # la huella de una fila sin datos
ILEGIBLE = "ilegible"                  # en vez de la huella, cuando la fila anterior no se pudo leer
PREVIA_ILEGIBLE = "PREVIA_ILEGIBLE"    # código de error con que nace esa tarea


def encendido() -> bool:
    return bool(getattr(settings, "RCE_ESPEJO", False))


def propias(hoja: str, celdas: dict) -> dict:
    """Las celdas con dato de las columnas que el espejo copia: las del esquema, sin las excluidas (PIN). Una columna
    que el esquema no conoce es un apunte ajeno: Diego escribe solo TOTAL_COLS y el espejo tampoco la mira."""
    copiadas = {c.nombre for c in esquema.hoja(hoja).columnas if not c.excluida}
    return {nombre: celda for nombre, celda in celdas.items() if nombre in copiadas and not es_vacia(celda)}


def huella(hoja: str, celdas: dict) -> str:
    """Huella de lo que el espejo copia de una fila. No lleva la firma del esquema (como `x_huella`): un despliegue que cambie una columna no
    debe volver ajenas las filas que ya estaban en la cola."""
    copiadas = propias(hoja, celdas)
    return huella_de_fila(copiadas, "espejo") if copiadas else FILA_VACIA


def encolar(hoja: str, huellas_previas: dict, operacion: str) -> None:
    """{número de fila: huella de la fila antes de la escritura}. Solo dentro de la transacción de esa escritura: si
    una de las dos no queda, la otra tampoco."""
    if not connections[ALIAS].in_atomic_block:
        raise RuntimeError("La tarea del espejo se encola dentro de la transacción de la escritura.")
    ahora = timezone.now()
    TareaEspejo.objects.using(ALIAS).bulk_create(
        [TareaEspejo(hoja=hoja, fila=fila, operacion=operacion, creado=ahora, huella_previa=previa,
                     error=PREVIA_ILEGIBLE if previa == ILEGIBLE else "")
         for fila, previa in sorted(huellas_previas.items())], batch_size=200)
