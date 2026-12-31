# Usuarios de Kaptus desde Coordinación: plan de implementación

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** que Manuel y Diego creen usuarios de Kaptus desde `/coordinacion/usuarios`, sin entrar al servidor.

**Architecture:** un servicio nuevo, `coordinacion/usuarios.py`, valida y escribe en `MOVIL_USUARIOS` y `KINESIOLOGOS` con `rce.logica.repo`, bajo el candado `movil`. La vista solo muestra, revisa y llama al servicio. Sin migraciones.

**Tech Stack:** Django, pytest-django, Python 3.13, plantillas sin JavaScript.

**Spec:** `docs/superpowers/specs/2026-12-22-usuarios-kaptus-coordinacion-design.md`

## Global Constraints
- Rama `feature/usuarios-kaptus-coordinacion`; PR en borrador hacia `develop`. No mergear sin revisión independiente.
- Solo datos inventados en pruebas, PR y capturas. Textos de pantalla en español.
- Sin JavaScript; toda escritura es POST con CSRF; respuestas con `Cache-Control: no-store` (`_pagina`).
- `admin`, `museo` y `tester` nunca se leen del formulario. Ningún PIN se genera ni se muestra.
- Los registros de log no llevan correos ni nombres.
- Preparar una vez: `cd servidor && python3.13 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt`.

## Review Focus
1. Dos coordinadores crean el mismo correo a la vez: queda uno; el otro ve «Ya existe…» (Tarea 1).
2. Un médico con las iniciales de un kinesiólogo: se rechaza, nunca firma como él (Tarea 1).
3. Un correo que tuvo acceso antes: la clave y las sesiones viejas no sirven (Tarea 1).
4. Se manipula el formulario entre «Revisar» y «Crear», o se agrega `admin=SI`: se revalida y se ignora (Tarea 2).
5. La base clínica está ocupada o caída: aviso claro, nada a medias y sin error 500 (Tareas 1 y 2).

## Archivos
- Crear `servidor/coordinacion/usuarios.py`: reglas y escritura.
- Crear `servidor/coordinacion/templates/coordinacion/usuarios.html`: lista, formulario, revisión y mensaje.
- Crear `servidor/coordinacion/pruebas/test_usuarios.py` y `test_usuarios_pantalla.py`.
- Modificar `servidor/coordinacion/formularios.py`, `vistas.py`, `urls.py`, `templates/coordinacion/base.html` y `dotacion.html`.
- Modificar `servidor/LEEME.md`: apartado propio.

---

### Tarea 1: servicio de alta

**Files:** Create `servidor/coordinacion/usuarios.py` · Test `servidor/coordinacion/pruebas/test_usuarios.py`

**Interfaces**
- Consumes: `repo.insertar(hoja, celdas) -> int`, `repo.leer(hoja) -> list`; `candado.bajo_candado("movil", 30)` y `candado.Ocupado`; `dotacion.correo_normal`, `dotacion.fila_usuario`, `dotacion.leer_dotacion`, `dotacion.iniciales_rce`; `movil.auditoria.registrar(ahora, usuario, accion, detalle, obligatoria=True)`; `indivisible.BitacoraFallo`.
- Produces:
  - `ROLES: dict[str, str]`: `KINE_CLINICO`→`Kinesiólogo`, `MEDICO`→`Médico`, `INTERNO`→`Interno`, `SUPERVISION`→`Supervisión`, `COORDINACION`→`Coordinación`, `TENS`→`TENS`.
  - `TURNOS = ("", "T1", "T2", "T3", "T4", "24 HRS", "SUBROGANCIA", "REEMPLAZO")`
  - `@dataclass(frozen=True) class Alta: correo: str; nombre: str; rol: str; turno: str; firma: str`
  - `revisar(correo, nombre, rol, turno) -> Alta | str`: no escribe.
  - `crear(correo, nombre, rol, turno, quien: str, ahora: datetime) -> Alta | str`
  - `listar() -> list[dict]`: `nombre, correo, rol, turno, firma`, por nombre.
  - Errores (str): `CORREO`, `NOMBRE`, `ROL`, `TURNO`, `CORREO_REPETIDO`, `FIRMA_USADA`, `OCUPADO`, `NO_GUARDADO`.

- [ ] **Paso 1: pruebas que fallan**

```python
from datetime import timedelta

import pytest

from coordinacion import usuarios
from movil import dotacion
from movil.models import Credencial, LlaveHuella, Pase, Sesion
from movil.pruebas.conftest import AHORA, con_bases, filas
from rce.logica import candado, indivisible, repo
from rce.logica.kinesiologos import firma_de_email

pytestmark = con_bases
QUIEN = "coordinadora@e.test"


def crear(correo="ana@e.test", nombre="Ana Inventada Prueba", rol="MEDICO", turno="24 HRS"):
    return usuarios.crear(correo, nombre, rol, turno, QUIEN, AHORA)


def test_medico_queda_en_la_dotacion_y_sin_firma_del_pc():
    r = crear(" Ana@E.test ", "Dra. Ana Inventada Prueba")
    assert r == usuarios.Alta("ana@e.test", "Ana Inventada Prueba", "MEDICO", "24 HRS", "AIP")
    u = dotacion.usuario_de("ana@e.test")
    assert (u["rol"], u["turno"], u["admin"], u["museo"], u["tester"]) == ("MEDICO", "24 HRS", False, False, False)
    assert firma_de_email("ana@e.test") is None and repo.leer("KINESIOLOGOS") == []


def test_kinesiologo_recibe_firma_activa():
    assert crear(rol="KINE_CLINICO", turno="T1").firma == "AIP"
    assert firma_de_email("ana@e.test") == "AIP"


@pytest.mark.parametrize("cambio, error", [
    ({"correo": "sin-arroba"}, "CORREO"), ({"correo": "ñandú@e.test"}, "CORREO"),
    ({"nombre": "Dra. "}, "NOMBRE"), ({"nombre": "Ana"}, "NOMBRE"), ({"nombre": "Ana " + "x" * 120}, "NOMBRE"),
    ({"nombre": "=Ana Prueba"}, "NOMBRE"), ({"rol": "ADMIN"}, "ROL"), ({"turno": "T9"}, "TURNO"),
])
def test_rechazos_no_guardan(cambio, error):
    assert crear(**cambio) == error
    assert repo.leer(dotacion.HOJA) == []


def test_correo_repetido_en_cualquiera_de_las_dos_hojas():
    crear()
    assert crear("ANA@e.test", "Otra Persona Distinta") == "CORREO_REPETIDO"
    repo.insertar("KINESIOLOGOS", {"FIRMA": "ZZZ", "NOMBRE": "Zoe", "EMAIL": "zoe@e.test", "ACTIVO": False})
    assert crear("zoe@e.test", "Zoe Otra Inventada") == "CORREO_REPETIDO"


@pytest.mark.parametrize("activo", [True, False])
def test_nadie_toma_las_iniciales_de_un_kinesiologo(activo):
    repo.insertar("KINESIOLOGOS", {"FIRMA": "aip", "NOMBRE": "Aldo", "EMAIL": "aldo@e.test", "ACTIVO": activo})
    assert crear() == "FIRMA_USADA"


def test_tampoco_las_de_otro_de_la_dotacion():
    crear()
    assert crear("alba@e.test", "Alba Isla Pino") == "FIRMA_USADA"


def test_no_hereda_accesos_viejos_del_correo():
    c, vence = "ana@e.test", AHORA + timedelta(days=1)
    Credencial.objects.create(correo=c, pin_hash="vieja")
    Sesion.objects.create(huella="a" * 64, correo=c, creada=AHORA, vence=vence)
    crear()
    for modelo in (Credencial, Sesion, Pase, LlaveHuella):
        assert not modelo.objects.filter(correo=c).exists()


def test_audita_a_quien_crea():
    crear()
    f = filas("MOVIL_AUDITORIA")[-1]
    assert (f["usuario"], f["accion"], f["detalle"]) == (QUIEN, "alta_usuario", "ana@e.test; MEDICO; 24 HRS")


def test_si_falla_la_auditoria_no_queda_nada(monkeypatch):
    def falla(*a, **k):
        raise indivisible.BitacoraFallo("MOVIL_AUDITORIA")
    monkeypatch.setattr(usuarios.auditoria, "registrar", falla)
    assert crear(rol="KINE_CLINICO") == "NO_GUARDADO"
    assert repo.leer(dotacion.HOJA) == [] and repo.leer("KINESIOLOGOS") == []


def test_base_ocupada(monkeypatch):
    def ocupado(*a, **k):
        raise candado.Ocupado("movil")
    monkeypatch.setattr(usuarios.candado, "bajo_candado", ocupado)
    assert crear() == "OCUPADO"


def test_revisar_no_escribe():
    assert usuarios.revisar("ana@e.test", "Ana Inventada Prueba", "MEDICO", "").firma == "AIP"
    assert repo.leer(dotacion.HOJA) == []
```

- [ ] **Paso 2: verlas fallar.** `.venv/bin/pytest -q coordinacion/pruebas/test_usuarios.py` → falla al importar `coordinacion.usuarios`.
- [ ] **Paso 3: implementar** las firmas de arriba. Decisiones fijas:
  - Nombre: espacios colapsados; se quita un prefijo `^(dr|dra|klgo|klga)\.?\s+` sin distinguir mayúsculas; mínimo dos palabras, máximo 120, solo letras, espacio, `'`, `-` y `.` (así ninguna celda parte con `=`).
  - Correo: `correo_normal`, ASCII, máximo 254, `validate_email`.
  - `crear` abre `transaction.atomic()` (base `default`) y, **dentro**, `bajo_candado("movil", 30)`. Dentro del candado llama a `revisar` otra vez, inserta y audita. La base clínica confirma primero.
  - Los accesos viejos se borran en `default`, dentro del `atomic` exterior y **antes** de abrir el candado, solo si el correo no está ya en la dotación: `Credencial`, `Sesion`, `Pase`, `CodigoCorreo`, `LlaveHuella`. Si `revisar` rechaza dentro del candado, `transaction.set_rollback(True)` los restituye.
  - `candado.Ocupado` → `OCUPADO`; `BitacoraFallo` y `DatabaseError` → `NO_GUARDADO`, con log del tipo de error solamente.
  - `KINESIOLOGOS` recibe `FIRMA, NOMBRE, EMAIL, ACTIVO=True, APOYO=False`; ninguna columna `PIN_*`.
  - `listar`: firma de `KINESIOLOGOS` por correo si existe; si no, `iniciales_rce`.
- [ ] **Paso 4: verlas pasar.** Mismo comando → todo pasa, 0 omitidas.
- [ ] **Paso 5: guardar.** `git add servidor/coordinacion/usuarios.py servidor/coordinacion/pruebas/test_usuarios.py && git commit -m "Coordinación: servicio para crear usuarios de Kaptus"`

---

### Tarea 2: pantalla

**Files:** Create `templates/coordinacion/usuarios.html`, `pruebas/test_usuarios_pantalla.py` · Modify `formularios.py`, `vistas.py`, `urls.py`, `templates/coordinacion/base.html`, `templates/coordinacion/dotacion.html` (todo en `servidor/coordinacion/`)

**Interfaces**
- Consumes: todo lo que produce la Tarea 1; `movil.codigo.activo() -> bool`.
- Produces: `UsuarioFormulario(correo, nombre, rol, turno)`; vista `usuarios(request)` en `path("usuarios", vistas.usuarios)`. El POST lleva `paso=revisar` o `paso=crear`; otro valor se trata como `revisar`.

Textos fijos:

| Código | Mensaje |
|---|---|
| `CORREO` | Revisa el correo: no parece válido. |
| `NOMBRE` | Escribe nombre y apellido, sin números ni símbolos. |
| `ROL` | Elige un rol de la lista. |
| `TURNO` | Elige un turno de la lista. |
| `CORREO_REPETIDO` | Ya existe un usuario con ese correo. |
| `FIRMA_USADA` | Esa firma ya la usa otra persona. Agrega el segundo apellido. |
| `OCUPADO` | El servicio está ocupado. Intenta de nuevo en unos segundos. |
| `NO_GUARDADO` | No se guardó nada. Intenta de nuevo; si se repite, avísale a Manuel. |

Mensaje para copiar, con `{base}` = `KAPTUS_URL_PUBLICA`:

> Hola {nombre}. Ya tienes cuenta en Kaptus. Entra a {base}/app/, toca «Olvidé mi contraseña» y escribe este correo: {correo}. Te llegará un código para crear tu contraseña. Si no lo ves, revisa el spam.

Para `KINE_CLINICO` se agrega: «Con la misma contraseña entras en el PC: {base}/rce/». Antes de fijarlo, confirmar en `src/celular` el rótulo real del botón y usar ese. Si `codigo.activo()` es falso, en vez del mensaje: «El código por correo está apagado: pídele a Manuel una clave temporal para esta persona.»

- [ ] **Paso 1: pruebas que fallan**

```python
import pytest
from django.test import Client

from coordinacion import usuarios as servicio
from coordinacion.pruebas.conftest import CORREO_COORD
from movil import codigo, dotacion
from movil.pruebas.conftest import con_bases, filas
from rce.logica import repo

pytestmark = con_bases
RUTA = "/coordinacion/usuarios"
DATOS = {"correo": "ana@e.test", "nombre": "Ana Inventada Prueba", "rol": "MEDICO", "turno": "24 HRS"}


def enviar(cliente, paso, **cambios):
    return cliente.post(RUTA, {**DATOS, "paso": paso, **cambios})


def test_exige_sesion_y_segundo_factor(usuario_sin_otp):
    assert Client().get(RUTA)["Location"] == "/coordinacion/entrar"
    assert enviar(usuario_sin_otp, "crear")["Location"] == "/coordinacion/segundo-factor"
    assert repo.leer(dotacion.HOJA) == []


def test_exige_csrf(cliente_coord_csrf_estricto):
    assert enviar(cliente_coord_csrf_estricto, "crear").status_code == 403


def test_revisar_muestra_la_firma_y_no_guarda(cliente_coord):
    r = enviar(cliente_coord, "revisar")
    html = r.content.decode()
    assert r.status_code == 200 and r["Cache-Control"] == "no-store"
    assert "AIP" in html and "Crear usuario" in html
    assert repo.leer(dotacion.HOJA) == []


def test_crear_guarda_audita_y_muestra_el_mensaje(cliente_coord, monkeypatch, settings):
    settings.KAPTUS_URL_PUBLICA = "https://kaptus.example"
    monkeypatch.setattr(codigo, "activo", lambda: True)
    html = enviar(cliente_coord, "crear", admin="SI", museo="SI", tester="SI").content.decode()
    assert "https://kaptus.example/app/" in html and "https://kaptus.example/rce/" not in html
    u = dotacion.usuario_de("ana@e.test")
    assert (u["admin"], u["museo"], u["tester"]) == (False, False, False)
    assert filas("MOVIL_AUDITORIA")[-1]["usuario"] == CORREO_COORD


def test_al_kinesiologo_le_da_tambien_el_pc(cliente_coord, monkeypatch, settings):
    settings.KAPTUS_URL_PUBLICA = "https://kaptus.example"
    monkeypatch.setattr(codigo, "activo", lambda: True)
    assert "https://kaptus.example/rce/" in enviar(cliente_coord, "crear", rol="KINE_CLINICO").content.decode()


def test_sin_codigo_por_correo_lo_dice(cliente_coord, monkeypatch):
    monkeypatch.setattr(codigo, "activo", lambda: False)
    assert "clave temporal" in enviar(cliente_coord, "crear").content.decode()


def test_crear_revalida_aunque_se_haya_revisado(cliente_coord):
    enviar(cliente_coord, "revisar")
    r = enviar(cliente_coord, "crear", rol="ADMIN")
    assert "Elige un rol de la lista." in r.content.decode() and repo.leer(dotacion.HOJA) == []


@pytest.mark.parametrize("error, texto", [("OCUPADO", "está ocupado"), ("NO_GUARDADO", "No se guardó nada")])
def test_fallas_con_aviso_y_sin_500(cliente_coord, monkeypatch, error, texto):
    monkeypatch.setattr(servicio, "crear", lambda *a, **k: error)
    r = enviar(cliente_coord, "crear")
    assert r.status_code == 200 and texto in r.content.decode() and DATOS["correo"] in r.content.decode()


def test_el_nombre_se_escapa(cliente_coord):
    assert "<script>" not in enviar(cliente_coord, "revisar", nombre="<script> x").content.decode()


def test_la_lista_antigua_avisa(cliente_coord):
    html = cliente_coord.get("/coordinacion/").content.decode()
    assert "Lista antigua de TENS" in html and "no da acceso a Kaptus" in html and RUTA in html
```

- [ ] **Paso 2: verlas fallar.** `.venv/bin/pytest -q coordinacion/pruebas/test_usuarios_pantalla.py` → 404 en la ruta.
- [ ] **Paso 3: implementar.** `UsuarioFormulario` usa `CharField` para los cuatro campos, así los mensajes salen del servicio. En la revisión, los datos van en campos ocultos, con «Crear usuario» y «Corregir». Si `listar()` falla con `DatabaseError`, la página muestra el texto de `OCUPADO`. En el menú, «Usuarios de Kaptus» va primero y «Dotación» pasa a «Lista antigua de TENS».
- [ ] **Paso 4: verlas pasar junto con las anteriores.** `.venv/bin/pytest -q coordinacion` → todo pasa.
- [ ] **Paso 5: guardar.** `git add servidor/coordinacion && git commit -m "Coordinación: pantalla Usuarios de Kaptus"`

---

### Tarea 3: documentación y comprobación

**Files:** Modify `servidor/LEEME.md`

- [ ] **Paso 1:** agregar «Usuarios de Kaptus» bajo «Cuentas de coordinación»: qué escribe, regla de firmas, qué no hace y que en Diego no existe.
- [ ] **Paso 2: batería completa.** `.venv/bin/pytest -q -n 4` (o sin `-n` si no está pytest-xdist) → 0 fallan; comparar las omitidas con las de `develop`.
- [ ] **Paso 3: en local, con usuarios inventados y ancho de celular:** crear un médico y un kinesiólogo; probar correo repetido y firma usada; el kinesiólogo entra a `/rce/` y el médico no.
- [ ] **Paso 4: guardar y abrir el PR en borrador** hacia `develop`, con el checklist del Paso 3. En «Solo en dispositivo real»: abrirla en un iPhone y recibir el código por correo.
- [ ] **Paso 5: revisión independiente** con un agente que no programó, enfocada en Review Focus. Corregir, marcar listo y esperar CI (incluye MariaDB) antes de integrar.
