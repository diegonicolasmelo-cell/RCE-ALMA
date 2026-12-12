"""La cola del espejo: qué filas hay que copiar a la planilla. Solo apunta a la fila (hoja y número); lo que se copia
se lee de la base al momento de escribir.

Una tarea por escritura, sin fundirlas: quien escribe solo hace INSERT (no se disputa ninguna fila de la cola) y el
trabajador borra exactamente las tareas que alcanzó a leer, así una escritura que llega entremedio nunca se pierde.

Cada tarea guarda además la huella con llave (HMAC, como `x_huella`) de la fila ANTES de la escritura. Con ella el
trabajador reconoce si la fila de la planilla es la que Django cree o ya es de otro registro."""
from django.conf import settings
from django.db import connections
from django.utils import timezone

from rce.enrutador import ALIAS
from rce.models import TareaEspejo
from rce.traslado.conversion import es_vacia, huella_de_fila

INSERTAR, ESCRIBIR, BORRAR = "insertar", "escribir", "borrar"
FILA_VACIA = ""   # la huella de una fila sin datos


def encendido() -> bool:
    return bool(getattr(settings, "RCE_ESPEJO", False))


def huella(celdas: dict) -> str:
    """Huella de una fila. No lleva la firma del esquema (como `x_huella`): un despliegue que cambie una columna no
    debe volver ajenas las filas que ya estaban en la cola."""
    if all(es_vacia(celda) for celda in celdas.values()):
        return FILA_VACIA
    return huella_de_fila(celdas, "espejo")


def encolar(hoja: str, huellas_previas: dict, operacion: str) -> None:
    """{número de fila: huella de la fila antes de la escritura}. Solo dentro de la transacción de esa escritura: si
    una de las dos no queda, la otra tampoco."""
    if not connections[ALIAS].in_atomic_block:
        raise RuntimeError("La tarea del espejo se encola dentro de la transacción de la escritura.")
    ahora = timezone.now()
    TareaEspejo.objects.using(ALIAS).bulk_create(
        [TareaEspejo(hoja=hoja, fila=fila, operacion=operacion, creado=ahora, huella_previa=previa)
         for fila, previa in sorted(huellas_previas.items())], batch_size=200)
