"""Lado Django del ensayo del corte y de la vuelta atrás (diseño 7.1): lo llama `node scripts/ensayo-corte.cjs`.

    DEBUG=true python manage.py ensayo_corte <carpeta>

La carpeta trae `exportacion/` (la copia INVENTADA de la planilla, formato rce-exportacion/1) y `corte.json` (llaves
inventadas, el censo que mostró el Apps Script, la cola del teléfono y los pedidos de después del corte). Hace, sobre
dos bases SQLite temporales nuevas: traslado final + comprobaciones + repetición, censo idéntico, el teléfono y la
pantalla después del corte, el solo lectura de Django (si ya existe `RCE_SOLO_LECTURA`, bloque 4a) y la cuenta de lo
escrito después del corte. Deja `resultado.json` en la carpeta (sin valores de celdas) y borra sus bases.
Se niega sin DEBUG: no es para un servidor de verdad."""
import hashlib
import json
import secrets
import shutil
import tempfile
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from django.conf import settings
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import connections

from .movil_ensayo import Command as MovilEnsayo

ZONA = ZoneInfo("America/Santiago")
HOJAS_KAPTUS = {"KAPTUS_CONTROLES": "ID_CONTROL", "KAPTUS_EVENTOS": "ID_EVENTO"}


def _sha(texto: str) -> str:
    return hashlib.sha256(texto.encode()).hexdigest()


class _Ensayo:
    def __init__(self, carpeta: Path, cliente, pantalla_cliente):
        self.carpeta, self.cliente, self.pantalla_cliente = carpeta, cliente, pantalla_cliente
        self.datos = json.loads((carpeta / "corte.json").read_text(encoding="utf-8"))
        self.pasos, self.ahora = [], None

    # -- utilidades --
    def anotar(self, paso, titulo, estado, evidencia):
        self.pasos.append({"paso": paso, "titulo": titulo, "estado": estado,
                           "evidencia": evidencia if isinstance(evidencia, list) else [evidencia]})

    def reloj(self, r: dict) -> None:
        hora = r["hora"] + (":00" if len(r["hora"]) == 5 else "")
        self.ahora = datetime.fromisoformat(f"{r['fecha']}T{hora}").replace(tzinfo=ZONA)

    def sustituir(self, v):
        from rce.logica import js, repo
        if isinstance(v, list):
            return [self.sustituir(x) for x in v]
        if isinstance(v, dict):
            return {k: self.sustituir(x) for k, x in v.items()}
        if v == "@app":
            return self.datos["llaves"]["app"]
        if isinstance(v, str) and v.startswith("@pidCama:"):
            cama = repo.buscar("CAMAS_ESTADO", "ID_CAMA", v.split(":", 1)[1]) or {}
            return js.texto(cama.get("PATIENT_ID", ""))
        return v

    def telefono(self, cuerpo: dict) -> dict:
        from rce.logica import js
        return self.cliente.post("/movil/exec", data=js.stringify(self.sustituir(cuerpo)),
                                 content_type="text/plain;charset=utf-8").json()

    def pantalla(self, accion: str, datos: dict) -> dict:
        """Como la pantalla servida por Django (bloque 4a): sesión de pantalla SOLO en la cookie `rce_sesion`, con CSRF
        de verdad (cliente con `enforce_csrf_checks`, cookie `csrftoken` + cabecera + Origin) y nada en el cuerpo.
        Cada pedido abre su sesión, como quien entra con correo + PIN (el PIN no se prueba aquí: lo cubre 4a), y manda
        `X-RCE-Persona` con ese correo, como el adaptador (arreglo A4: sin ella una escritura se rechaza)."""
        from urllib.parse import quote

        from django.middleware.csrf import _get_new_csrf_string

        from movil import ingreso
        from rce.logica import js
        from rce.pantalla import sesion as sesion_pantalla
        token, _ = ingreso.abrir_sesion(self.datos["correoRce"], self.ahora, pantalla=True)
        csrf = _get_new_csrf_string()
        self.pantalla_cliente.cookies[sesion_pantalla.COOKIE] = token
        self.pantalla_cliente.cookies["csrftoken"] = csrf
        cuerpo = {"accion": accion, "datos": self.sustituir(datos)}
        # Como el adaptador de la pantalla (arreglo A4): quién cree tener la pestaña, con encodeURIComponent.
        return self.pantalla_cliente.post("/rce/api", data=js.stringify(cuerpo), content_type="text/plain;charset=utf-8",
                                          HTTP_X_CSRFTOKEN=csrf, HTTP_ORIGIN="http://testserver", HTTP_X_RCE_USO="1",
                                          HTTP_X_RCE_PERSONA=quote(self.datos["correoRce"], safe="")).json()

    @staticmethod
    def filas_por_hoja() -> dict:
        from rce import esquema
        from rce.logica import repo
        return {h: len(repo.leer(h)) for h in esquema.hojas()}

    @staticmethod
    def ids_kaptus() -> set:
        from rce.logica import js, repo
        return {js.texto(f.get(col, "")) for h, col in HOJAS_KAPTUS.items() for f in repo.leer(h)}

    # -- pasos --
    def correr(self) -> dict:
        from movil.pruebas import paridad as p1
        from rce.api.pruebas import paridad as p2
        from rce.models import PropiedadScript
        from rce.traslado import carga, comprobaciones
        from rce.traslado.ensayo import _resumen_de_carga
        from rce.traslado.lector import Exportacion
        from tens import reloj as reloj_tens

        reloj_tens.ahora = lambda: self.ahora
        d = self.datos
        self.reloj(d["trasCorte"]["reloj"])

        # 3. Traslado final, comprobaciones exactas y repetición.
        exportacion = Exportacion(self.carpeta / "exportacion")
        primera = carga.trasladar(exportacion, "rce")
        informe = comprobaciones.comprobar(exportacion, "rce")
        segunda = carga.trasladar(exportacion, "rce")
        repetible = carga.sin_cambios(segunda)
        self.anotar("3", "Traslado final de la copia a Django y comprobaciones exactas (6.7)",
                    "OK" if informe.limpio and repetible else "FALLA",
                    ["primera carga: " + _resumen_de_carga(primera),
                     "comprobaciones: " + ("LIMPIO" if informe.limpio else "CON DIFERENCIAS"),
                     "segunda carga sin cambios: " + ("sí" if repetible else "NO")]
                    + ([] if informe.limpio else [linea for linea in informe.lineas() if "DIFERENCIA" in linea.upper()][:8]))
        self.anotar("3b", "Indicadores y REM de cada mes, Apps Script contra Django, en la copia", "FALTA",
                    "las comprobaciones del traslado aún no los comparan (LEEME, etapa 2: decisión 2); con datos reales, en el servidor")
        antes = self.filas_por_hoja()
        ids_antes = self.ids_kaptus()
        props_antes = dict(PropiedadScript.objects.using("rce").values_list("clave", "valor"))

        # Censo idéntico: lo que muestra la pantalla en Django = lo que mostró el Apps Script.
        censo = self.pantalla("GET_TODAS_CAMAS", {})
        g = d["censoAppsScript"]
        crudas = []
        p1._dif(g, p2.podar_vacios(g, p2.secretos_por_forma(p1.enmascarar(censo))), "", crudas)
        self.anotar("3c", "Censo de camas idéntico en la pantalla (GET_TODAS_CAMAS) antes y después del traslado",
                    "OK" if not crudas else "FALLA",
                    "igual en las 14 camas" if not crudas else [f"{r}: Apps Script {json.dumps(a, ensure_ascii=False)[:80]} ≠ Django "
                                                                f"{json.dumps(b, ensure_ascii=False)[:80]}" for r, a, b in crudas[:8]])

        # 5. Después del corte: el teléfono (que ahora habla con Django) y la pantalla.
        t = d["trasCorte"]
        r_pin = self.telefono(t["pinAnterior"])
        self.anotar("5a", "El PIN de antes en Django", "FALTA" if not r_pin.get("ok") else "OK",
                    [f"login con el PIN de la planilla → {json.dumps(r_pin, ensure_ascii=False)[:90]}",
                     "los PIN no se trasladan (credenciales): cada persona define el suyo al primer ingreso. Decidir con "
                     "Diego MOVIL_PRIMER_PIN para el enrolamiento (LEEME, hallazgo del bloque 5: la app no deja usar el temporal)"])
        r_cola = self.telefono({"accion": "sincronizar", "token": "@app", "paraRce": d["cola"]}) if d["cola"] else None
        r_nuevo = self.telefono(t["nuevo"])
        r_camas = self.telefono(t["tomarCamas"])
        sabana = self.pantalla(t["sabana"]["api"], t["sabana"]["datos"])
        vistos = {x.get("ID_CONTROL") for x in ((sabana.get("data") or {}).get("kaptus") or [])}
        esperados = [x["id"] for x in d["cola"]] + [x["id"] for x in t["nuevo"]["paraRce"] if x["cama"] == 4] + ["ctl-m7-0003"]
        en_sabana = [e for e in esperados if e in vistos]
        ok5 = ((r_cola is None or (r_cola.get("ok") and r_cola["rce"]["estado"] == "entregado" and not r_cola["rce"]["rechazados"]))
               and r_nuevo.get("ok") and r_nuevo["rce"]["estado"] == "entregado" and r_camas.get("ok"))
        cuatro = [e for e in esperados if e != d["cola"][0]["id"]] if d["cola"] else esperados
        ok_sabana = all(e in vistos for e in cuatro)
        self.anotar("5", "Tras el corte: el teléfono vacía su cola y anota en Django; la sábana lo muestra",
                    "OK" if ok5 and ok_sabana else "FALLA",
                    [f"cola ({len(d['cola'])}) → {json.dumps((r_cola or {}).get('rce'), ensure_ascii=False)}; nuevo → "
                     f"{json.dumps(r_nuevo.get('rce'), ensure_ascii=False)}; misCamas ok: {r_camas.get('ok')}",
                     f"sábana de la 4 (GET_HISTORIAL_PACIENTE): {', '.join(sorted(v for v in vistos if v))} "
                     f"(el control de antes del corte, trasladado, y el nuevo)"])

        # V1. Vuelta atrás: Django en solo lectura (bloque 4a: RCE_SOLO_LECTURA).
        s = d["soloLecturaDjango"]
        self.reloj(s["reloj"])
        self.cola_telefono = []
        if not hasattr(settings, "RCE_SOLO_LECTURA"):
            self.solo_lectura = "PENDIENTE"
            r = self.telefono(s["telefono"])
            self.anotar("V1", "Django en solo lectura (RCE_SOLO_LECTURA): el teléfono recibe OCUPADO_REINTENTAR y nada se escribe",
                        "PENDIENTE", ["el interruptor llega con el bloque 4a (aún no está en develop): este paso queda preparado; "
                                      "al llegar, el ensayo lo comprueba solo",
                                      f"sin él, el teléfono sigue escribiendo en Django: {json.dumps(r.get('rce'), ensure_ascii=False)}"])
        else:
            self.solo_lectura = "OK"
            settings.RCE_SOLO_LECTURA = True
            try:
                filas = self.filas_por_hoja()
                r_tel = self.telefono(s["telefono"])
                r_pan = self.pantalla(s["pantalla"]["api"], s["pantalla"]["datos"])
                lect = self.pantalla("GET_TODAS_CAMAS", {})
                quietas = filas == self.filas_por_hoja()
            finally:
                settings.RCE_SOLO_LECTURA = False
            tel_ok = r_tel.get("ok") is False and r_tel.get("error") == "OCUPADO_REINTENTAR"
            pan_ok = r_pan.get("ok") is False and "SOLO_LECTURA" in (r_pan.get("codigo"), r_pan.get("error"))
            if tel_ok:
                self.cola_telefono = self.sustituir(s["telefono"]["paraRce"])
            self.anotar("V1", "Django en solo lectura (RCE_SOLO_LECTURA): el teléfono recibe OCUPADO_REINTENTAR y nada se escribe",
                        "OK" if tel_ok and pan_ok and quietas and lect.get("ok") else "FALLA",
                        [f"teléfono → {json.dumps(r_tel, ensure_ascii=False)[:80]}; pantalla {s['pantalla']['api']} → "
                         f"{json.dumps(r_pan, ensure_ascii=False)[:80]}",
                         f"filas sin cambios: {'sí' if quietas else 'NO'}; la pantalla sigue leyendo: {lect.get('ok') is True}"])

        # Lo escrito después del corte (sin valores): lo que el espejo tendría que devolver a la planilla.
        despues = self.filas_por_hoja()
        ids = sorted(self.ids_kaptus() - ids_antes)
        props = dict(PropiedadScript.objects.using("rce").values_list("clave", "valor"))
        return {"pasos": self.pasos, "colaTelefono": self.cola_telefono, "soloLecturaDjango": self.solo_lectura,
                "escritoTrasCorte": {"filas": {h: despues[h] - antes.get(h, 0) for h in despues if despues[h] != antes.get(h, 0)},
                                     "ids": ids},
                "propiedadesTrasCorte": sorted(k for k in props if props.get(k) != props_antes.get(k))}


class Command(BaseCommand):
    help = "Ensayo del corte (7.1), lado Django, sobre una copia INVENTADA: lo llama scripts/ensayo-corte.cjs."
    requires_system_checks = []

    def add_arguments(self, parser):
        parser.add_argument("carpeta", help="Carpeta con exportacion/ y corte.json (la arma scripts/ensayo-corte.cjs).")

    def handle(self, *args, carpeta, **opciones):
        if not settings.DEBUG:
            raise CommandError("ensayo_corte solo corre con DEBUG=true (datos inventados, bases temporales).")
        from django.test import Client
        from django.test.utils import setup_test_environment

        carpeta = Path(carpeta)
        if not (carpeta / "corte.json").exists() or not (carpeta / "exportacion" / "manifiesto.json").exists():
            raise CommandError("La carpeta no trae corte.json y exportacion/: la arma scripts/ensayo-corte.cjs.")
        datos = json.loads((carpeta / "corte.json").read_text(encoding="utf-8"))
        bases = tempfile.mkdtemp(prefix="ensayo-corte-")
        try:
            MovilEnsayo()._configurar(bases)
            # La llave de la app de la copia (inventada) como huella en Django: los teléfonos siguen con la suya.
            settings.MOVIL_LLAVE_HASH = _sha(datos["llaves"]["app"])
            settings.MOVIL_LLAVE_ESTACION_HASH = _sha(datos["llaves"]["estacion"])
            settings.MOVIL_EXIGIR_SESION = False
            settings.MOVIL_SIN_LLAVE = False
            settings.MOVIL_LIMITE_PETICIONES_ORIGEN = (10 ** 6, settings.MOVIL_LIMITE_PETICIONES_ORIGEN[1])
            settings.RCE_LIMITE_PETICIONES_ORIGEN = (10 ** 6, settings.RCE_LIMITE_PETICIONES_ORIGEN[1])
            # Llaves de identidad de un solo uso: lo cifrado en el ensayo no se puede abrir después.
            settings.RCE_LLAVE_IDENTIDAD, settings.RCE_LLAVE_HUELLA_RUT = secrets.token_hex(32), secrets.token_hex(32)
            call_command("migrate", verbosity=0, interactive=False)
            call_command("migrate", database="rce", verbosity=0, interactive=False)
            setup_test_environment()
            resultado = _Ensayo(carpeta, Client(), Client(enforce_csrf_checks=True)).correr()
        finally:
            connections.close_all()
            shutil.rmtree(bases, ignore_errors=True)
        resultado["basesBorradas"] = not Path(bases).exists()
        (carpeta / "resultado.json").write_text(json.dumps(resultado, ensure_ascii=False), encoding="utf-8")
        self.stdout.write(f"ensayo_corte: {len(resultado['pasos'])} pasos; bases temporales borradas: {resultado['basesBorradas']}")
