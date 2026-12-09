# Servidor Kaptus: pertenencias (R27–R35) en Django

Spec: `backend/tens-apps-script/Logica.gs` (fuente de verdad: `tensColumnas().PERTENENCIAS`, el bloque de
`tensSincronizar` que arma `salida.pertenencias`, y las funciones `tensLimitesPertenencias`, `tensPareceRut`,
`tensItemsDeTexto`, `tensPertEstado`, `tensPacienteEnVista`, `tensPertEntrega`, `tensPertenenciasRecibir`,
`tensPertenenciasVisibles`), introducido por el PR 19 (commit `e836d84`; ver `git diff e836d84^1 e836d84`).
Contexto: `docs/prd/PRD_KAPTUS_TENS.md` §9 (R27–R35), `servidor/LEEME.md`, diseño
`docs/superpowers/specs/2026-12-08-servidor-kaptus-django-design.md`.

## Global Constraints

- Django habla el mismo contrato que `Logica.gs`: una diferencia no declarada es un defecto del servidor y se
  corrige con pruebas, nunca relajando la comparación. Toda diferencia de borde inevitable se anota en
  `servidor/LEEME.md` («Discrepancias plan vs Logica.gs» o «Diferencias deliberadas»).
- Contrato exacto: el campo `pertenencias` de la respuesta de `sincronizar` existe **solo** si el cuerpo trae
  `pertenencias` como arreglo (aunque vacío); sin él, la respuesta no cambia. `SOLO_LECTURA` también si llegan
  pertenencias con la escritura apagada. Respuesta: `{aceptados:[id], rechazados:[{id,motivo}], filas:[...]}`;
  filas de pacientes visibles, sin `correo`, ordenadas por `pid` y luego `version`, con las claves
  `id,pid,cama,version,tipo,texto,entrega(lista),recibe(null si vacío),anticipada,cerrada,previo(null si vacío),autor,escritoEn,en`.
- Motivos de rechazo y su orden de evaluación exactamente como `tensPertenenciasRecibir`: FORMATO, PACIENTE,
  CERRADA, VERSION, LARGO, RUT, EGRESADO, SIN_LISTA, EN_CENSO, LISTA_DISTINTA. Idempotente por `id`.
  Límites: texto 2000, líneas 60, recibe 40 (longitudes en unidades UTF-16 como JS: usar los ayudantes de
  `tens/formato.py`). `autor` = nombre de la persona (60) o su correo; `correo` normalizado se guarda pero
  nunca sale a los teléfonos. Auditoría `pertenencias_version` / `pertenencias_entrega` con detalle `"<pid> v<n>"`.
- Regex de RUT y separación en ítems idénticas a `tensPareceRut` / `tensItemsDeTexto` (incluidos los guiones
  Unicode `‐‑–`, la viñeta inicial `-*•·`, `\r?\n`). En JS `\s` y `\d` son Unicode/ASCII respectivamente: en
  Python usar `re.ASCII` donde `\d` deba ser solo 0-9 y comprobar que `\s` cubra lo mismo que en JS.
- Privacidad: ninguna respuesta ni tabla lleva nombre, RUT, edad exacta ni diagnóstico del paciente. El texto
  libre recibe **exactamente** la regla de `Logica.gs` (rechazo `RUT` por `tensPareceRut`), ni más ni menos;
  anotarlo en `servidor/LEEME.md`.
- Estilo de las etapas anteriores: reglas puras en `servidor/tens/logica/`, base en `servidor/tens/servicio/`,
  modelo y migración nueva (`0006_…`) que corra en SQLite y MariaDB: `id`/`pid`/`previo` con la colación
  binaria que ya usa el proyecto (ver migración `0004_colacion_mariadb.py`) y todo bajo el candado de
  `acceso.bajo_candado`, en la misma transacción que el resto de `sincronizar`. Horas UTC ISO con ms.
- Pruebas primero: portar a Python los casos de `describe("pertenencias (R27–R35)")` de
  `src/tens/servicio/logica.test.ts` con el mismo nombre (texto del `it`).
- No se modifica `src/`, `backend/tens-apps-script/` ni `e2e/tens.cjs`. Si una falla parece venir de la app o
  de la prueba, detenerse y reportarlo con evidencia.
- Python solo en `servidor/.venv`; `mysqlclient` no compila en este Mac (se instala todo menos eso). Playwright:
  `NODE_PATH=/Users/manuelfuentes/Developer/kaironda-demo-video/node_modules`. Commits en español terminados en
  `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`; nunca `git commit` sin `-m`; sin push ni PR.

## Task 1: Reglas, modelo, migración y sincronizar con pertenencias

- Nuevo `servidor/tens/logica/pertenencias.py` con las reglas puras (límites, `parece_rut`, `items_de_texto`,
  estado, validación de entrega) y `servidor/tens/servicio/pertenencias.py` (recibir y visibles).
- Modelo `Pertenencia` con las columnas de la hoja PERTENENCIAS (+ migración 0006), conectado en
  `servicio/sincronizar.py` igual que en `tensSincronizar` (usa el censo/pacientes visibles que ya calcula).
- Pruebas: `servidor/tens/pruebas/test_pertenencias.py` con los casos portados de `logica.test.ts` (mismos
  nombres) más los de borde que haga falta (colación, idempotencia, UTF-16, candado). Toda la batería en verde.
- Revisar si `servicio/respaldo.py`, `servicio/archivo.py` (diferencia 4) o la limpieza enumeran tablas y
  decidir qué corresponde a `Pertenencia` siguiendo a `Logica.gs` (que no archiva ni borra PERTENENCIAS);
  el respaldo debe incluir la tabla nueva si enumera tablas.

## Task 2: Ensayo, paridad, e2e y LEEME

- Modo de ensayo de Django (`tens/ensayo.py`, comando `tens_ensayo`) igual al servidor de Node del PR 19:
  tercera persona `tens3@ensayo.cl` (nombre «TENS Tres (ensayo)», turno T3, PIN 1234, activada) y ruta
  `GET /_ensayo/pertenencias` → `{ok:true, pertenencias:[filas con las claves de la hoja, incluido correo]}`.
- Escenario `servidor/paridad/escenarios/pertenencias.json` que ejercite crear, editar, conflicto VERSION,
  RUT, entrega con EN_CENSO/anticipada, CERRADA y teléfono sin el campo; `npm run tens:paridad` 5/5 IGUAL.
- `npm run build && npm run build:tens` y e2e con `E2E_TENS_SERVIDOR=django`: los mismos puntos OK que contra
  Node, ninguna FALLA. Actualizar `servidor/LEEME.md` (paridad 5/5, conteo de puntos e2e, regla de privacidad
  del texto libre, diferencias de borde).
