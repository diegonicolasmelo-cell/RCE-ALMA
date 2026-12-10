"""La base clínica va aparte de la de TENS (diseño de la mudanza, 6.1): un respaldo, un permiso o un error de
una no toca la otra. Los modelos de `rce` viven en el alias `rce` (y, en un ensayo, en `rce_ensayo`); todo lo
demás, en `default`. Ninguna tabla clínica se crea en la base de TENS ni al revés."""

ALIAS = "rce"
ALIAS_ENSAYO = "rce_ensayo"
APLICACION = "rce"


def es_alias_clinico(alias: str) -> bool:
    return alias == ALIAS or alias.startswith(ALIAS + "_")


class EnrutadorRce:
    def db_for_read(self, model, **hints):
        return ALIAS if model._meta.app_label == APLICACION else None

    def db_for_write(self, model, **hints):
        return ALIAS if model._meta.app_label == APLICACION else None

    def allow_relation(self, obj1, obj2, **hints):
        return None

    def allow_migrate(self, db, app_label, **hints):
        if app_label == APLICACION:
            return es_alias_clinico(db)
        return False if es_alias_clinico(db) else None
