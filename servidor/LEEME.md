# Servidor Kaptus (Django)

Servidor que replica el contrato de `backend/tens-apps-script/Logica.gs`. Etapa 1: local.

## Arranque
```bash
cd servidor
python3 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/pytest -q
```

Sin `DEBUG=true`, el servidor exige `SECRET_KEY`, `KAPTUS_LLAVE_HASH` y `KAPTUS_PIMIENTA`, además de `ALLOWED_HOSTS` (hosts separados por coma) (ver `.env.example`).

## Discrepancias plan vs Logica.gs
- Tarea 2: `normalizar(b)` mantiene la firma del plan (Logica.gs no le pasa la config). Igual que Logica.gs, **no** pone tope a `ml` ni a `tempC` (eso es «confirmar» en la app) y **recorta** `noMedida`/`obs`/`motivo` a 60/140/140 unidades UTF-16 en vez de rechazarlos.
- Tarea 2: `paciente_desde_fila` devuelve siempre `ocupando: True`, como Logica.gs (el núcleo TS respeta `ocupando: false`).
- Tarea 2 (ronda 1): `leer_iso` acepta solo `YYYY-MM-DDTHH:MM[:SS[.fracción]](Z|±HH:MM)`; recorte y largos replican JS (`recortar_js`, `largo_utf16`). Un par sustituto partido por el recorte a 60/140 unidades se descarta entero (JS dejaría una mitad suelta), así que el texto puede quedar 1 unidad más corto que el tope.
- Tarea 2 (ronda 2): un `tempC` que tras `Math.round(x*10)/10` sería Infinity (p. ej. 1e308) Logica.gs lo guardaría como Infinity (JSON lo vuelve null); el servidor lo **rechaza** (`normalizar` -> None). Un entero que `float()` no puede convertir o que da Infinity no cuenta como número (como en JS).
- Tarea 3: `CensoEnsayo` lleva `edad` (como la fuente ficticia `CENSO_ENSAYO` de Logica.gs); `Paciente` no (solo `rango_edad`). Un texto vacío de registro/paciente sale `null` en el JSON, como una celda vacía de la hoja. `config.leer` interpreta los números como `Number()` de JS (decimal, exponente, `0x`/`0o`/`0b`; rechaza `nan`, `inf`, `1_000`) y `escritura` falsa con `false|no|0` sin importar mayúsculas. `poner_prop` guarda `str(valor)` (Python da `True`, JS `true`: hoy solo se guardan textos).
- Tarea 4: los casos del bloque «entrar y activar» que en `logica.test.ts` comprueban la sesión con `sincronizar` aquí usan `acceso.sesion_vigente` (lo primero que hace `tensSincronizar`); la Tarea 6 suma `sincronizar` al despacho de la fixture `pedir`. Diferencias de borde, sin cambio de contrato: un `pin` con un sustituto UTF-16 suelto cuenta como PIN errado (JS lo hashearía con U+FFFD); un correo con NUL o sustituto suelto no encuentra a nadie (→ `PIN`/`CODIGO`); `equipo` se corta a 60 unidades UTF-16 sin dejar medio par y sin NUL. `codigo_activacion` también corre bajo el candado (Codigo.gs no lo toma para el código; sí para desbloquear/desactivar). El hash del PIN (lento a propósito) se calcula fuera del candado y se vuelve a comprobar dentro solo si el hash guardado cambió entre medio. `reloj.fijar` ignora un texto que no es fecha con zona y devuelve `False`, como `POST /_ensayo/reloj` del servidor de ensayo.
- Tarea 5: `refrescar` rechaza todo (`FORMATO_CENSO`, auditando `censo_rechazado` con el número de fila) si el origen no es lista, trae una fila mala o repite un `pid`; no toca la copia ni `CENSO_EN`. Un paciente que reaparece vuelve a `ocupando` con `visto_en` nuevo. `archivar` (diferencia 4) marca `archivado_en` solo en registros aún no archivados, con la condición `visto_en < ahora − 7 días` (como `Date.parse(vistoEn) < limite`); `visibles` usa `visto_en >= ahora − 7 días`. Ambos usan el candado de `acceso` (`_bajo_candado`, que traduce base ocupada en `OCUPADO_REINTENTAR`). La fixture `censo_de_seis` ahora llama a `censo.refrescar` en vez de crear `Paciente` a mano.
