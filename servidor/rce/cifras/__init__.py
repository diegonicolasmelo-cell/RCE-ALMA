"""Comparación repetible de las cifras del REM 28, del tablero de indicadores y de las estadísticas (condición 6 del
corte a Django): el código de Diego (Google, `scripts/rce-cifras.cjs`) y el de Django corren sobre la MISMA
exportación `rce-exportacion/1`, mes a mes, y se comparan casilla a casilla.

- `juego`: convierte la siembra inventada (`servidor/paridad/rce/cifras/datos/siembra.json`) en una exportación.
- `salida`: deja solo números (y claves permitidas) y lo AFIRMA; nada de nombres, RUT ni textos.
- `calculo`: el lado Django sobre el alias `rce` ya cargado.
- `comparar`: diferencia dos salidas y aplica las diferencias deliberadas declaradas.

Uso en `servidor/paridad/rce/LEEME.md`, «Cifras mes a mes»."""
from pathlib import Path

CARPETA = Path(__file__).resolve().parents[2] / "paridad" / "rce" / "cifras"
SIEMBRA = CARPETA / "datos" / "siembra.json"
CLAVES = CARPETA / "claves.json"
DIFERENCIAS = CARPETA / "diferencias.json"
GRABACIONES = CARPETA / "grabaciones"
FUENTES = ("PARALELO", "CELULAR", "EVOLUCION")
