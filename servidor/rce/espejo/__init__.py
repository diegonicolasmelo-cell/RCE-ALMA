"""Espejo hacia la planilla (diseño de la mudanza, 6.8): después del corte, cada fila que Django escribe se copia a la
planilla de Google del RCE, para poder volver al Apps Script de Diego sin perder lo anotado. Nace APAGADO (`RCE_ESPEJO`).

- `cola`: deja una tarea por fila tocada, en la misma transacción que la escritura. La usa `rce/logica/repo.py`.
- `google`: el libro de Google (única parte del servidor que pide permiso de edición).
- `trabajador`: vacía la cola (`manage.py rce_espejo`) y compara base y planilla (`--comprobar`)."""
