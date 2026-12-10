"""El alias clínico `rce` corre en READ COMMITTED en MariaDB, como `default`: el candado (`rce.logica.candado`) y el
reintento del número de fila de `repo.insertar` dependen de ver lo que otra conexión ya confirmó (con REPEATABLE
READ, el valor por defecto de InnoDB, el reintento no vería la fila del otro). Revisión del bloque 1."""
import importlib
import sys

import pytest
from django.db import connections

from rce.enrutador import ALIAS

URL = "mysql://usuario:clave-inventada@db.inventado.test:3306/kaptus_rce"


@pytest.fixture
def ajustes(monkeypatch):
    def importar(**entorno):
        for k, v in entorno.items():
            monkeypatch.setenv(k, v)
        sys.modules.pop("kaptus.settings", None)
        return importlib.import_module("kaptus.settings")
    yield importar
    monkeypatch.undo()
    sys.modules.pop("kaptus.settings", None)


def test_el_alias_rce_se_configura_en_read_committed(ajustes):
    s = ajustes(DEBUG="true", DATABASE_RCE_URL=URL, RCE_LLAVE_IDENTIDAD="llave-a-inventada",
                RCE_LLAVE_HUELLA_RUT="llave-b-inventada")
    assert s.DATABASES["rce"]["ENGINE"] == "django.db.backends.mysql"
    assert s.DATABASES["rce"]["OPTIONS"]["isolation_level"] == "read committed"


@pytest.mark.skipif(connections[ALIAS].vendor != "mysql", reason="solo con KAPTUS_PRUEBAS_DB=mysql://…")
@pytest.mark.django_db(databases=[ALIAS])
def test_mariadb_la_conexion_rce_esta_en_read_committed():
    from django.db import DatabaseError
    with connections[ALIAS].cursor() as c:
        try:
            c.execute("SELECT @@SESSION.transaction_isolation")
        except DatabaseError:  # MariaDB antes de 11.1 solo tiene tx_isolation
            c.execute("SELECT @@SESSION.tx_isolation")
        assert c.fetchone()[0] == "READ-COMMITTED"
