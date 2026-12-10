"""Juego de datos INVENTADOS con la forma de la planilla del RCE-KINE, para probar el modelo y el traslado sin
tocar un solo dato real (la etapa 0 de la mudanza no está dada).

Nada aquí salió de la planilla: los nombres son de fantasía, los RUT usan el rango 99.990.xxx (que no se asigna a
personas) y los correos terminan en `@inventado.example`. Es determinista: la misma semilla da la misma
exportación. Trae a propósito los casos raros del mapa de datos (ver `CASOS`), para que el traslado y las
comprobaciones los vean antes que los datos reales."""
import json
import random
import uuid
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from . import esquema
from .traslado.lector import FORMATO

SEMILLA = 20261210
COLUMNA_DESCONOCIDA = "COLUMNA_NUEVA_DE_DIEGO"
HOJA_CON_COLUMNA_DESCONOCIDA = "TIMELINE"
HOJA_CON_COLUMNA_FALTANTE = "SUGERENCIAS"
HOJA_SOLO_ENCABEZADOS = "FALLAS_VM"
HOJA_AUSENTE = "TURNOS"

# Los casos raros que cubre el juego (plan de la etapa 2, sección 7). La prueba recorre esta lista.
CASOS = (
    "fila vacía en medio", "filas recortadas", "hoja con solo encabezados", "columna desconocida",
    "columna faltante", "texto en columna booleana", "número como texto", "decimal en columna entera",
    "fecha en otro formato", "marca de tiempo con desfase", "marca de tiempo sin milisegundos", "JSON inválido",
    "JSON con espacios", "evolución sin episodio", "episodio provisorio", "paciente sin nombre", "reingreso",
    "episodio en viva y archivo", "evolución repetida", "camas de prueba", "cama vacía", "rutAutor con correo",
    "fila _verificacion", "nombre con tilde, ñ y emoji", "texto largo", "columna legada",
    "UPOT_MEDIDAS con dos tipos", "propiedades secretas", "RUT como número", "episodio desconocido",
    "número en columna de texto", "hoja que no se traslada", "PIN que no se copia",
)

_NOMBRES = ("Ñandú", "Zoraida", "Eustaquio", "Brígida", "Anacleto", "Úrsula", "Pánfilo", "Remedios", "Sinforoso",
            "Ágata", "Telésforo", "Güendolina")
_APELLIDOS = ("Inventado", "De Mentira", "Ficticio", "Imaginario", "Supuesto", "Fantasía")
_PALABRAS = ("estable", "sin cambios", "en destete", "pendiente", "leve", "moderado", "severo", "ok", "N/A",
             "se suspende", "control", "progresa")
_INICIO = date(2026, 8, 1)


def _dv(numero: int) -> str:
    suma, factor = 0, 2
    for digito in reversed(str(numero)):
        suma += int(digito) * factor
        factor = 2 if factor == 7 else factor + 1
    resto = 11 - suma % 11
    return {11: "0", 10: "K"}.get(resto, str(resto))


def rut_inventado(n: int, con_puntos=True) -> str:
    numero = 99_990_000 + n
    if not con_puntos:
        return f"{numero}{_dv(numero)}"
    texto = f"{numero:,}".replace(",", ".")
    return f"{texto}-{_dv(numero)}"


class _Generador:
    def __init__(self, semilla: int):
        self.azar = random.Random(semilla)
        self.hojas = {}
        self.vivos = []       # episodios en cama
        self.archivados = []  # episodios egresados

    # ── valores por tipo ──
    def uuid(self) -> str:
        return str(uuid.UUID(int=self.azar.getrandbits(128), version=4))

    def fecha(self) -> str:
        return (_INICIO + timedelta(days=self.azar.randrange(120))).isoformat()

    def ts(self) -> str:
        momento = datetime(2026, 8, 1, tzinfo=timezone.utc) + timedelta(seconds=self.azar.randrange(120 * 86400),
                                                                         milliseconds=self.azar.randrange(1000))
        return momento.strftime("%Y-%m-%dT%H:%M:%S.") + f"{momento.microsecond // 1000:03d}Z"

    def correo(self) -> str:
        return f"kine{self.azar.randrange(1, 9)}@inventado.example"

    def nombre(self) -> str:
        return f"{self.azar.choice(_NOMBRES)} {self.azar.choice(_APELLIDOS)}"

    def valor(self, tipo: str):
        if tipo == "texto":
            return self.azar.choice(_PALABRAS)
        if tipo == "entero":
            return self.azar.randrange(0, 200)
        if tipo == "decimal":
            return round(self.azar.uniform(0, 100), 1)
        if tipo == "bool":
            return self.azar.random() < 0.5
        if tipo == "fecha":
            return self.fecha()
        if tipo == "ts":
            return self.ts()
        if tipo == "uuid":
            return self.uuid()
        if tipo == "email":
            return self.correo()
        if tipo == "json":
            return json.dumps({"n": self.azar.randrange(10), "nota": self.azar.choice(_PALABRAS), "ítems": [1, 2.5]},
                              ensure_ascii=False, separators=(",", ":"))
        raise ValueError(tipo)

    def fila(self, hoja: str, fijos: dict = None, densidad=0.4) -> dict:
        """Una fila {columna: celda}: cada columna se llena con cierta probabilidad; `fijos` manda."""
        celdas = {}
        for columna in esquema.hoja(hoja).columnas:
            if self.azar.random() < densidad:
                celdas[columna.nombre] = self.valor(columna.tipo)
        celdas.update(fijos or {})
        return {nombre: celda for nombre, celda in celdas.items() if celda != ""}

    # ── la hoja como la entrega la API: encabezados y filas recortadas a la derecha ──
    def armar(self, hoja: str, filas: list, encabezados: list = None) -> None:
        definicion = esquema.hoja(hoja)
        encabezados = encabezados or [c.nombre for c in definicion.columnas]
        valores = [encabezados] if definicion.filas_encabezado == 1 else [[hoja], encabezados]
        valores += [[] for _ in range(definicion.filas_encabezado - len(valores))]
        for celdas in filas:
            if celdas is None:  # una fila vacía en medio de la hoja
                valores.append([])
                continue
            desconocidas = [c for c in celdas if c not in encabezados]
            if desconocidas:
                raise ValueError(f"{hoja}: celdas sin encabezado: {desconocidas}")
            fila = [celdas.get(nombre, "") for nombre in encabezados]
            while fila and fila[-1] == "":
                fila.pop()
            valores.append(fila)
        self.hojas[hoja] = valores

    # ── las hojas ──
    def camas(self) -> None:
        filas = []
        for cama in range(1, 21):
            fijos = {"ID_CAMA": str(cama), "OCUPADA": False}
            if cama in (6, 13, 18):  # camas vacías
                filas.append(fijos)
                continue
            n = len(self.vivos)
            episodio = {"id": self.uuid(), "cama": str(cama), "nombre": self.nombre(), "rut": rut_inventado(n)}
            if cama == 3:
                episodio["id"] = "rce-pid-inventado-03"              # episodio provisorio del celular
            if cama == 7:
                episodio["nombre"] = "Sin nombre · cama 7"
            if cama == 9:
                episodio["nombre"] = "Ñandú Güemes-Muñoz 🫁 José María"   # tilde, ñ, diéresis y emoji
            if cama == 11:
                episodio["rut"] = 99_990_011                         # un RUT guardado como número
            fijos.update({
                "OCUPADA": True, "PATIENT_ID": episodio["id"], "NOMBRE": episodio["nombre"], "RUT": episodio["rut"],
                "COD_HOSPITAL": f"FICHA-INV-{cama:03d}", "EDAD": 30 + cama, "UPOT_MEDIDAS": "PRONO 16 h",
            })
            if cama == 12:
                fijos["EDAD"] = "74"                                  # número guardado como texto
            if cama in (19, 20):
                fijos["NOMBRE"] = f"PRUEBA cama {cama}"               # camas de prueba
            self.vivos.append(episodio)
            filas.append(self.fila("CAMAS_ESTADO", fijos))
        self.armar("CAMAS_ESTADO", filas)

    def archivo(self) -> None:
        filas = []
        for n in range(15):
            episodio = {"id": self.uuid(), "nombre": self.nombre(), "rut": rut_inventado(100 + n)}
            if n == 0:  # reingreso: la misma persona que la cama 1, con el RUT escrito sin puntos ni guion
                episodio["nombre"] = self.vivos[0]["nombre"]
                episodio["rut"] = rut_inventado(0, con_puntos=False)
            self.archivados.append(episodio)
            filas.append(self.fila("ARCHIVO_PACIENTES", {
                "PATIENT_ID": episodio["id"], "NOMBRE": episodio["nombre"], "RUT": episodio["rut"]}))
        self.armar("ARCHIVO_PACIENTES", filas)

    def _evolucion(self, hoja: str, episodio: dict, dia: int, turno: str, extra: dict = None) -> dict:
        fecha = (_INICIO + timedelta(days=dia)).isoformat()
        fijos = {
            "ID_EVOLUCION": self.uuid(), "PATIENT_ID": episodio["id"], "TURNO_KEY": f"{fecha}_{turno}",
            "FECHA": fecha, "TURNO": turno, "PAC_NOMBRE": episodio["nombre"], "TIMESTAMP": self.ts(),
            "AUTOR_EMAIL": self.correo(), "ID_CAMA": episodio.get("cama", ""),
        }
        fijos.update(extra or {})
        return self.fila(hoja, fijos, densidad=0.35)

    def evoluciones(self) -> None:
        vivas = []
        for episodio in self.vivos:
            for dia in range(self.azar.randrange(1, 4)):
                for turno in ("D", "N"):
                    vivas.append(self._evolucion("EVOLUCIONES", episodio, dia, turno))
        uno = self.vivos[0]
        raras = [
            {"SED_BNM": "SI", "HEMO_MULTI_DVA": "TRUE"},                                  # texto en booleana
            {"DIA_ESTADIA": "12", "VENT_FR": "18"},                                       # número como texto
            {"DIAS_VM": 3.5},                                                             # decimal en entera
            {"FECHA_INICIO_VM": "01/08/2026"},                                            # fecha en otro formato
            {"TIMESTAMP": "2026-08-05T10:00:00-04:00"},                                   # marca con desfase
            {"TIMESTAMP": "2026-08-05T14:00:00Z"},                                        # sin milisegundos
            {"FASE_JSON": "{mal cerrado"},                                                # JSON inválido
            {"FASE_JSON": '{"fase": 2, "desde": "2026-08-03"}'},                          # JSON con espacios
            {"EX_MP": "Texto largo inventado. " * 260},                                   # más de 5.000 caracteres
            {"LEGACY_IPAP_MAX_DUP": 18, "UPOT_MEDIDAS": True},                            # legada; bool aquí
            {"PAC_COD": 4521},                                                            # número en columna de texto
            {"TIMESTAMP": "2026-08-05 10:00"},                                            # marca sin zona
            {"PAC_AISL_LISTA": "null"},                                                   # el texto «null»
        ]
        for n, extra in enumerate(raras):
            vivas.append(self._evolucion("EVOLUCIONES", uno, 10 + n, "D", extra))
        repetida = self._evolucion("EVOLUCIONES", uno, 40, "N")
        vivas += [repetida, dict(repetida, ID_EVOLUCION=self.uuid())]                      # (episodio, turno) repetido
        sin_episodio = self._evolucion("EVOLUCIONES", {"id": "", "nombre": self.nombre()}, 41, "D")
        sin_episodio.pop("PATIENT_ID", None)
        vivas.append(sin_episodio)
        vivas.append(self._evolucion("EVOLUCIONES", {"id": self.uuid(), "nombre": self.nombre()}, 42, "D"))  # desconocido
        vivas.insert(5, None)                                                              # fila vacía en medio
        self.armar("EVOLUCIONES", vivas)

        archivo = []
        for episodio in self.archivados:
            for dia in range(self.azar.randrange(1, 4)):
                archivo.append(self._evolucion("EVOLUCIONES_ARCHIVO", episodio, dia, "D"))
        archivo.append(self._evolucion("EVOLUCIONES_ARCHIVO", uno, 50, "D"))               # mismo episodio en viva y archivo
        self.armar("EVOLUCIONES_ARCHIVO", archivo)

    def genericas(self) -> None:
        """El resto de las hojas del esquema: filas con todos los tipos, unidas a episodios que existen."""
        hechas = set(self.hojas) | {HOJA_SOLO_ENCABEZADOS, HOJA_AUSENTE}
        episodios = [e["id"] for e in self.vivos + self.archivados]
        for nombre, definicion in esquema.hojas().items():
            if nombre in hechas or nombre.startswith("MOVIL_"):
                continue
            filas = []
            for _ in range(self.azar.randrange(3, 25)):
                fijos = {}
                if definicion.tiene(esquema.COLUMNA_EPISODIO):
                    fijos[esquema.COLUMNA_EPISODIO] = self.azar.choice(episodios)
                if nombre in ("REINTUBACIONES", "IMPORTAR"):
                    fijos["NOMBRE"] = self.nombre()
                if nombre == "KINESIOLOGOS":
                    fijos.update({"EMAIL": self.correo(), "PIN_SAL": "sal-inventada", "PIN_HUELLA": "huella-inventada"})
                filas.append(self.fila(nombre, fijos, densidad=0.6))
            encabezados = [c.nombre for c in definicion.columnas]
            if nombre == HOJA_CON_COLUMNA_DESCONOCIDA:
                encabezados.append(COLUMNA_DESCONOCIDA)
                for fila in filas[::2]:
                    fila[COLUMNA_DESCONOCIDA] = self.azar.choice(_PALABRAS)
            if nombre == HOJA_CON_COLUMNA_FALTANTE:
                faltante = encabezados.pop()
                for fila in filas:
                    fila.pop(faltante, None)
            self.armar(nombre, filas, encabezados)
        self.armar(HOJA_SOLO_ENCABEZADOS, [])
        self.hojas["CONFIG"] = [["CLAVE", "VALOR"], ["KAPTUS_NOMBRES_CELULAR", "FALSE"], ["KAPTUS_RUT_CELULAR", "FALSE"],
                                ["FREC_HME_DIAS", "1"], ["PULSE_ACTIVO", "TRUE"]]

    def movil(self) -> None:
        episodios_movil = [self.uuid() for _ in range(6)]
        for nombre in ("MOVIL_EPISODIOS", "MOVIL_CONTROLES", "MOVIL_EVENTOS", "MOVIL_APK"):
            filas = []
            for n in range(self.azar.randrange(4, 12)):
                registro = {"cama": self.azar.randrange(1, 19), "rutAutor": self.correo(), "tipo": "inventado",
                            "pidRce": self.vivos[n % len(self.vivos)]["id"], "rangoEdad": "60-69"}
                identificador = self.uuid()
                filas.append({
                    "id": identificador, "registradoEn": self.ts(),
                    "episodioId": identificador if nombre == "MOVIL_EPISODIOS" else self.azar.choice(episodios_movil),
                    "json": json.dumps(registro, ensure_ascii=False, separators=(",", ":")),
                })
            self.armar(nombre, filas)
        referencia = [{"id": "_verificacion", "episodioId": "_verificacion", "registradoEn": self.ts(),
                       "dato": "cifrado-inventado:verificacion"}]
        referencia += [{"id": self.uuid(), "episodioId": e, "registradoEn": self.ts(),
                        "dato": f"cifrado-inventado:{self.azar.getrandbits(64):016x}"} for e in episodios_movil[:4]]
        self.armar("MOVIL_REFERENCIA", referencia)
        usuarios = []
        for n, (rol, museo) in enumerate((("KINE_CLINICO", "SÍ"), ("COORDINACION", "TRUE"), ("MEDICO", ""),
                                          ("SUPERVISION", ""), ("INTERNO", ""), ("ROL_DESCONOCIDO", ""))):
            usuarios.append({"correo": f"kine{n + 1}@inventado.example", "sal": "sal-inventada",
                             "hashPin": "huella-inventada", "nombre": f"Kine Inventado {n + 1}", "turno": f"T{n % 4 + 1}",
                             "rol": rol, "museo": museo, "admin": "SÍ" if n == 1 else ""})
        self.armar("MOVIL_USUARIOS", usuarios)
        self.armar("MOVIL_AUDITORIA", [{"registradoEn": self.ts(), "usuario": self.correo(),
                                        "accion": "rechazo_identidad", "detalle": "cama 4"} for _ in range(5)])
        # Hojas que no se trasladan: la cola (vacía), el dibujo del REM y la hoja temporal de llaves.
        self.hojas["MOVIL_PENDIENTES_RCE"] = [["id", "creado", "json"]]
        self.hojas["REM_28"] = [["REM 28 — KINESIOLOGÍA (inventado)"], [], [], ["Sección A", 12, 3, "", 4]]
        self.hojas["_llaves_para_rce"] = [["nombre", "valor"], ["llave", "llave-inventada-no-es-secreto"]]

    def propiedades(self) -> dict:
        return {
            "MOVIL_DATOS_EPOCA": "3",
            "MOVIL_RCE_CORR_DESDE": "2026-11-30T12:00:00.000Z",
            "MOVIL_EPISODIOS_BORRADOS": json.dumps([self.uuid(), self.uuid()]),
            "MOVIL_REASIGNADOS": json.dumps([{"de": self.uuid(), "a": self.uuid()}]),
            "ASIG_TURNO_2026-12-01_D": json.dumps({"equipo": ["kine1@inventado.example"], "camas": {"1": "kine1"}}),
            "ASIG_TURNO_2026-12-01_N": json.dumps({"equipo": ["kine2@inventado.example"], "camas": {"2": "kine2"}}),
            # Estas NO deben pasar: llaves, secretos, pases y claves de coordinación (valores inventados).
            "KAPTUS_SERVIDOR_TOKEN": "token-inventado-no-es-secreto",
            "MOVIL_PIN_PEPPER": "pimienta-inventada",
            "MOVIL_PASE_0123abcd": json.dumps({"correo": "kine4@inventado.example", "rol": "SUPERVISION"}),
            "coord_hash_kine2": "hash-inventado",
            "BACKUP_FOLDER_ID": "carpeta-inventada",
        }


def generar(semilla: int = SEMILLA):
    """({hoja: valores como los entrega la API de Sheets}, {propiedad: valor})."""
    g = _Generador(semilla)
    g.camas()
    g.archivo()
    g.evoluciones()
    g.genericas()
    g.movil()
    return g.hojas, g.propiedades()


def escribir(carpeta, semilla: int = SEMILLA) -> Path:
    """Escribe la exportación inventada en `carpeta` con el formato `rce-exportacion/1`."""
    carpeta = Path(carpeta)
    carpeta.mkdir(parents=True, exist_ok=True)
    hojas, propiedades = generar(semilla)
    manifiesto = {"formato": FORMATO, "generado_en": "2026-12-10T12:00:00.000Z",
                  "origen": f"datos INVENTADOS (semilla {semilla})", "hojas": {}}
    for nombre, valores in hojas.items():
        archivo = f"{nombre}.json"
        (carpeta / archivo).write_text(json.dumps({"hoja": nombre, "valores": valores}, ensure_ascii=False),
                                       encoding="utf-8")
        manifiesto["hojas"][nombre] = {"archivo": archivo, "filas": len(valores)}
    (carpeta / "PROPIEDADES.json").write_text(json.dumps({"propiedades": propiedades}, ensure_ascii=False),
                                              encoding="utf-8")
    (carpeta / "manifiesto.json").write_text(json.dumps(manifiesto, ensure_ascii=False, indent=2), encoding="utf-8")
    return carpeta
