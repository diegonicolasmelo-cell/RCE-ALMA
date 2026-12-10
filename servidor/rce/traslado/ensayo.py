"""Ensayo de traslado (diseño de la mudanza, 6.7 puntos 3 y 4): sobre una base de ensayo **vacía**, crea las
tablas, carga la exportación, comprueba, repite la carga (tiene que no cambiar nada), vuelve a comprobar y **borra
todo**, dejando escrito que la base quedó vacía.

Protecciones:
- nunca corre sobre una base configurada del servidor (ni la de TENS ni la clínica);
- se niega si la base de ensayo ya tiene tablas (no borra nada que no haya creado él);
- usa llaves de cifrado de un solo uso: nada de lo cifrado en el ensayo se puede abrir después;
- el informe no trae valores de celdas, solo hojas, filas, columnas y cuentas;
- la base se borra aunque el ensayo falle a medias.

En hosting compartido una base no se crea ni se elimina por SQL (se hace en el panel): por eso el comando recibe
una base vacía y la devuelve vacía. Sin `DATABASE_RCE_ENSAYO_URL` usa un SQLite temporal, que se elimina."""
import os
import secrets
import shutil
import tempfile
from pathlib import Path

from django.conf import settings
from django.core.management import call_command
from django.db import connections
from django.test.utils import override_settings
from django.utils import timezone

from ..enrutador import ALIAS_ENSAYO
from . import carga, comprobaciones
from .lector import Exportacion


class ErrorDeEnsayo(Exception):
    """El ensayo no se puede correr. El mensaje no trae datos ni credenciales."""


def _identidad_de(base: dict) -> tuple:
    nombre = str(base.get("NAME"))
    if str(base.get("ENGINE", "")).endswith("sqlite3"):
        nombre = os.path.abspath(nombre)
    return (base.get("ENGINE"), nombre, base.get("HOST") or "", str(base.get("PORT") or ""))


def _bases_del_servidor() -> dict:
    return settings.DATABASES


def _configuracion(carpeta_temporal: Path) -> tuple:
    """(ajustes de la base de ensayo, descripción para el informe)."""
    url = getattr(settings, "RCE_BASE_ENSAYO_URL", "")
    if not url:
        return ({"ENGINE": "django.db.backends.sqlite3", "NAME": str(carpeta_temporal / "ensayo.sqlite3")},
                "SQLite temporal")
    from kaptus.settings import _base_de_datos

    base = _base_de_datos(url)
    base.pop("TEST", None)
    for alias, configurada in _bases_del_servidor().items():
        if _identidad_de(configurada) == _identidad_de(base):
            raise ErrorDeEnsayo(f"La base de ensayo es la misma que la base «{alias}» del servidor: el ensayo no corre ahí.")
    motor = base["ENGINE"].rsplit(".", 1)[-1]
    return base, f"{motor} «{base['NAME']}»"


def _registrar(base: dict) -> None:
    bases = dict(connections.settings)
    bases[ALIAS_ENSAYO] = base
    connections.settings = connections.configure_settings(bases)


def _quitar() -> None:
    if ALIAS_ENSAYO in connections.settings:
        connections[ALIAS_ENSAYO].close()
        try:
            del connections[ALIAS_ENSAYO]
        except AttributeError:
            pass
        del connections.settings[ALIAS_ENSAYO]


def _tablas() -> list:
    conexion = connections[ALIAS_ENSAYO]
    with conexion.cursor() as cursor:
        return conexion.introspection.table_names(cursor, include_views=True)


def _borrar_todo() -> int:
    """Borra todas las tablas de la base de ensayo y devuelve cuántas quedan (debe ser 0)."""
    conexion = connections[ALIAS_ENSAYO]
    tablas = _tablas()
    with conexion.cursor() as cursor:
        if conexion.vendor == "mysql":
            cursor.execute("SET FOREIGN_KEY_CHECKS = 0")
        for tabla in tablas:
            cursor.execute(f"DROP TABLE IF EXISTS {conexion.ops.quote_name(tabla)}")
        if conexion.vendor == "mysql":
            cursor.execute("SET FOREIGN_KEY_CHECKS = 1")
    if not conexion.get_autocommit():
        conexion.commit()
    return len(_tablas())


def _resumen_de_carga(resumen: dict) -> str:
    hojas = resumen["hojas"].values()
    return (f"{sum(h['filas'] for h in hojas)} filas en {len(resumen['hojas'])} hojas "
            f"(creadas {sum(h['creadas'] for h in hojas)}, cambiadas {sum(h['cambiadas'] for h in hojas)}, "
            f"borradas {sum(h['borradas'] for h in hojas)}, sin cambio {sum(h['iguales'] for h in hojas)})")


def ensayar(carpeta, ignorar=(), muestra=None, semilla=0) -> tuple:
    """Corre el ensayo completo. Devuelve (¿limpio?, líneas del informe)."""
    lineas = [f"ENSAYO DE TRASLADO DEL RCE — {timezone.now():%Y-%m-%d %H:%M} UTC"]
    limpio, borrada = False, False
    temporal = Path(tempfile.mkdtemp(prefix="rce-ensayo-"))
    # Llaves de un solo uso: lo que se cifra en el ensayo no se puede abrir cuando termina.
    llaves = override_settings(RCE_LLAVE_IDENTIDAD=secrets.token_hex(32), RCE_LLAVE_HUELLA_RUT=secrets.token_hex(32))
    try:
        exportacion = Exportacion(carpeta)
        lineas.append(f"Exportación: {exportacion.origen or 'sin origen declarado'}, generada {exportacion.generado_en or '?'}")
        base, descripcion = _configuracion(temporal)
        lineas.append(f"Base de ensayo: {descripcion}")
        _registrar(base)
        llaves.enable()
        try:
            existentes = _tablas()
            if existentes:
                raise ErrorDeEnsayo(f"La base de ensayo no está vacía ({len(existentes)} tablas): el ensayo no la toca.")
            lineas.append("1. Base de ensayo vacía al empezar: sí")
            try:
                call_command("migrate", database=ALIAS_ENSAYO, verbosity=0, interactive=False)
                lineas.append(f"2. Tablas creadas: {len(_tablas())}")
                primera = carga.trasladar(exportacion, ALIAS_ENSAYO, ignorar)
                lineas.append("3. Primera carga: " + _resumen_de_carga(primera))
                informe = comprobaciones.comprobar(exportacion, ALIAS_ENSAYO, ignorar, muestra, semilla)
                lineas.append("4. Comprobaciones tras la primera carga:")
                lineas += informe.lineas()
                segunda = carga.trasladar(exportacion, ALIAS_ENSAYO, ignorar)
                repetible = carga.sin_cambios(segunda)
                lineas.append("5. Segunda carga (repetible): " + _resumen_de_carga(segunda)
                              + (" → sin cambios: sí" if repetible else " → sin cambios: NO"))
                informe2 = comprobaciones.comprobar(exportacion, ALIAS_ENSAYO, ignorar, muestra, semilla)
                lineas.append("6. Comprobaciones tras la segunda carga: "
                              + ("LIMPIO" if informe2.limpio else "CON DIFERENCIAS"))
                if not informe2.limpio:
                    lineas += informe2.lineas()
                limpio = informe.limpio and informe2.limpio and repetible
            finally:
                quedan = _borrar_todo()
                borrada = quedan == 0
                lineas.append(f"7. Base de ensayo borrada: {'sí' if borrada else 'NO'} ({quedan} tablas quedan)")
        finally:
            llaves.disable()
            _quitar()
    except (ErrorDeEnsayo, carga.ErrorDeTraslado) as error:
        lineas.append(f"EL ENSAYO NO SE PUDO COMPLETAR: {error}")
    except Exception as error:  # el informe no arrastra datos: solo el tipo del error
        lineas.append(f"EL ENSAYO FALLÓ: {type(error).__name__}"
                      + (f" — {error}" if error.__class__.__module__.startswith("rce.") else ""))
    finally:
        shutil.rmtree(temporal, ignore_errors=True)
    limpio = limpio and borrada
    lineas.append("RESULTADO DEL ENSAYO: " + ("LIMPIO" if limpio else "NO LIMPIO"))
    return limpio, lineas
