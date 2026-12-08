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
(ninguna por ahora)
