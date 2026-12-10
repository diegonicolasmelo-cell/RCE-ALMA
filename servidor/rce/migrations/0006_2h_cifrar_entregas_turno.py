"""Familia 2h, revisión de seguridad del PR #58: ENTREGAS_TURNO.SNAPSHOT_JSON (la entrega emitida, con nombre, edad y
diagnóstico de cada ficha) y ENTREGAS_TURNO.NOTAS (texto libre del kine) pasan a guardarse cifradas
(rce.esquema.IDENTIDAD). SNAPSHOT_JSON deja de ser JSON en la base (queda texto cifrado: un snapshot cortado a 45 000
ya no es un JSON inválido) y las filas que ya estaban en claro se cifran aquí, celda por celda, con la misma conversión
que usa `repo` (así se leen igual que antes). Mismo procedimiento que 0005_cifrar_resumen_y_desegreso.

Lo que esté en `x_crudo` o `x_desborde` pasa a la columna cifrada: una columna de identidad nunca los usa. Un valor que
ya es un cifrado de Fernet (`gAAAAA…`) no se vuelve a cifrar: la migración es repetible."""
import json

from django.db import migrations, models

_FERNET = "gAAAAA"


def _por_tandas(consulta, columna, tanda=200):
    """Las filas de a `tanda` (cada snapshot pesa hasta 45 000 caracteres): nunca la tabla entera en memoria."""
    desde = 0
    while True:
        lote = list(consulta.filter(fila__gt=desde).order_by("fila")
                    .values_list("fila", columna, "x_crudo", "x_desborde")[:tanda])
        if not lote:
            return
        yield from lote
        desde = lote[-1][0]


def _cifrar_columna(apps, schema_editor, columna, es_json):
    from rce import identidad
    from rce.traslado.conversion import json_canonico

    alias = schema_editor.connection.alias
    Modelo = apps.get_model("rce", "EntregasTurno")
    for fila, valor, crudo, desborde in _por_tandas(Modelo.objects.using(alias), columna):
        crudo, desborde = dict(crudo or {}), dict(desborde or {})
        if columna in crudo:
            celda = crudo.pop(columna)
        elif columna in desborde:
            celda = desborde.pop(columna)
        elif valor is None or valor == "" or valor.startswith(_FERNET):
            continue
        elif es_json:
            celda = json_canonico(json.loads(valor))   # el JSON que guardaba la base, como lo escribe la planilla
        else:
            celda = valor
        Modelo.objects.using(alias).filter(fila=fila).update(
            **{columna: identidad.cifrar(celda), "x_crudo": crudo, "x_desborde": desborde})


def cifrar(apps, schema_editor):
    _cifrar_columna(apps, schema_editor, "SNAPSHOT_JSON", es_json=True)
    _cifrar_columna(apps, schema_editor, "NOTAS", es_json=False)


class Migration(migrations.Migration):

    dependencies = [
        ('rce', '0005_cifrar_resumen_y_desegreso'),
    ]

    operations = [
        migrations.AlterField(
            model_name='entregasturno',
            name='SNAPSHOT_JSON',
            field=models.TextField(blank=True, db_column='SNAPSHOT_JSON', default=''),
        ),
        migrations.RunPython(cifrar, migrations.RunPython.noop),
    ]
