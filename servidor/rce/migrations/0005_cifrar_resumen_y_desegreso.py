"""Revisión de seguridad del PR #48: AUDIT_LOG.RESUMEN y ARCHIVO_PACIENTES.DESEGRESO_JSON pasan a guardarse cifradas
(rce.esquema.IDENTIDAD). DESEGRESO_JSON deja de ser JSON en la base (queda texto cifrado) y las filas que ya estaban
en claro se cifran aquí, celda por celda, con la misma conversión que usa `repo` (así se leen igual que antes).

Lo que esté en `x_crudo` (una celda fuera de tipo) pasa a la columna cifrada: una columna de identidad nunca usa
`x_crudo`. Un valor que ya es un cifrado de Fernet (`gAAAAA…`) no se vuelve a cifrar: la migración es repetible.
`x_huella` no se toca: con la firma nueva del esquema el próximo traslado reescribe esas filas desde la exportación."""
import json

from django.db import migrations, models

_FERNET = "gAAAAA"


def _por_tandas(consulta, columna, tanda=500):
    """Las filas de a `tanda` (AUDIT_LOG puede ser grande y sus resúmenes largos): nunca la tabla entera en memoria."""
    desde = 0
    while True:
        lote = list(consulta.filter(fila__gt=desde).order_by("fila")
                    .values_list("fila", columna, "x_crudo", "x_desborde")[:tanda])
        if not lote:
            return
        yield from lote
        desde = lote[-1][0]


def _cifrar_columna(apps, schema_editor, modelo, columna, es_json):
    from rce import identidad
    from rce.traslado.conversion import json_canonico

    alias = schema_editor.connection.alias
    Modelo = apps.get_model("rce", modelo)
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
    _cifrar_columna(apps, schema_editor, "AuditLog", "RESUMEN", es_json=False)
    _cifrar_columna(apps, schema_editor, "ArchivoPacientes", "DESEGRESO_JSON", es_json=True)


class Migration(migrations.Migration):

    dependencies = [
        ('rce', '0004_pendiente_rce'),
    ]

    operations = [
        migrations.AlterField(
            model_name='archivopacientes',
            name='DESEGRESO_JSON',
            field=models.TextField(blank=True, db_column='DESEGRESO_JSON', default=''),
        ),
        migrations.RunPython(cifrar, migrations.RunPython.noop),
    ]
