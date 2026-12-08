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
