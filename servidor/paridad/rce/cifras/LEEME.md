# Cifras mes a mes: REM 28, indicadores y estadísticas (Google vs Django)

Condición 6 del corte: el REM 28 y los indicadores de cada mes dan lo mismo en el RCE de Google (Diego) y en Django.
Uso y comandos en `../LEEME.md`, «Cifras mes a mes». Aquí, qué hay en la carpeta y qué prueba el juego.

- `datos/siembra.json`: el juego clínico INVENTADO, escrito a mano (hoja → filas). `manage.py rce_cifras_juego` lo
  convierte en una exportación `rce-exportacion/1` (todas las hojas del esquema, con sus filas de título).
- `grabaciones/google-<FUENTE>.json`: lo que calculó el código de Diego (`scripts/rce-cifras.cjs`) sobre ese juego,
  con `FUENTE_REM` = PARALELO, CELULAR y EVOLUCION (`FUENTE_REM_DESDE` = 2026-12: octubre y noviembre salen siempre de
  la evolución). `meta.commitKine` = 691eb09 (7.32). Solo números.
- `claves.json`: qué claves pueden salir en claro; el resto sale como huella `h:…` (ver `rce/cifras/salida.py`).
- `diferencias.json`: diferencias deliberadas ya declaradas en `servidor/LEEME.md` (hoy solo la hoja visual REM_28).

Cada período trae `rem28` (casilla «fila,columna» de la hoja REM_28), `rem` (cifras de la respuesta, también
`paralelo.evolucion/celular`), `estadisticasRem` (la fila de ESTADISTICAS_REM), `indicadores` (GET_INDICADORES del
mes) y `stats` (GET_STATS del mes); además el rango entero `2026-10..2027-01` (indicadores y estadísticas).

## Casos del juego (octubre 2026 a enero 2027; 12 camas)

| Paciente | Ficha | Qué prueba |
|---|---|---|
| C01 | 19 F, ACV, 3→20-oct, alta | Borde 15-19. Intubación, PVE frustra y superada, extubación 10:00 con reintubación 08:00 del día siguiente (22 h: precoz). PTO (KTM nivel 4), EMS, educación, IMT, B.3 (MRC, CPAx, PIM), KTM suspendida |
| C01B | reingreso de C01 (mismo RUT sin puntos), 10→30-nov | Reingreso en otro mes; fallece el ÚLTIMO día de noviembre; TQT y cambio de cánula |
| C02 | 20 M, TEC, 10→25-oct | Borde 20-24. Dos extubaciones y DOS reintubaciones del mismo paciente: 35 h (tardío, entre 24 y 48) y más de 48 h (no es fracaso). Autoextubación de madrugada (Noche), desvinculación con reconexión, válvula de fonación, KTM no realizada. Egreso «Óbito» (cuenta como alta) |
| C12 | 85 M, Quemados, 20→31-oct | ≥80. Fallece el ÚLTIMO día de octubre. Inicio de VNI, intubación, procedimiento |
| C03 | 64 F, 31-oct 23:40 → 31-dic | Borde 60-64. Ingreso en la Noche del 31 a las 23:xx (cuenta en octubre). Hospitalizada tres meses; egresa el 31-dic «Traslado a sala». Celular: control y KTM de la Noche del 31-dic a las 02:00 y 00:30 del 1-ene (son de diciembre) |
| C04 | 65 M, ingreso 1-nov 03:00 → 5-nov | Borde 65-69. RIESGO 1: evolución de ingreso en la Noche del 31-oct (FECHA 31-oct) y FECHA_INGRESO 1-nov: con la evolución no cuenta en ningún mes; GET_STATS sí la cuenta (sin filtro de episodio) |
| C09 / C09B | 30 F, 15→20-nov sin motivo / 25-nov→2-dic | Diagnóstico fuera de la lista (→ «Otros»); egreso SIN motivo; reingreso en el MISMO mes (RUT con y sin puntos) |
| C06 | 79 M, 1→20-dic, fallece | Borde 75-79. RIESGO 2a: extubación 23:30 y reintubación 01:00 de la misma Noche (evolución h = −22,5: no cuenta; celular 1,5 h). Evaluaciones del celular: MRC formal, FSS-ICU ANULADA, «dinamometría», una ANTERIOR al ingreso, una de relleno (CPAx) y Barthel (no formal). Control anulado |
| C07 | 45 F, desde 5-dic, ACTIVA | RIESGO 2b: extubación 01:00 del 8-dic (Noche del 7) y reintubación 22:00 del 8-dic (Noche del 8): evolución 45 h (tardío), celular 21 h (precoz). Extubación sin protocolo de noche con motivo (`sinPve` en el celular). PAC_EDAD «45 años» |
| C08 | 50 M, COVID-19, 10-dic → 15-ene «PCR» | Reintubación a 48 h justas (borde: tardío). TQT, VM prolongada (>7 días), cuff, desvinculación y reconexión, cambio de cánula en enero. «PCR» cuenta como alta |
| C10 | 14 M, LM, desde 15-dic, ACTIVO | Edad bajo el primer tramo. Celular: EMS dos veces en el mismo turno (cuenta 1), IMT, educación, PTO por el primer KTM nivel ≥4 del episodio (el segundo no suma), inicio de VNI (control previo en O2), KTM `realizada: false` |
| C05 | 80 F, ingreso 1-ene-2027 02:30, ACTIVA | RIESGO 1 en el cambio de AÑO: evolución de ingreso en la Noche del 31-dic; con la evolución no cuenta, con el celular cuenta en enero |
| C11 | 70 F, Sd. Post-UCI, desde 30-dic, ACTIVA | PAC_SEXO «femenino». Celular: KTM CORREGIDO del 31-dic (Noche) al 1-ene (Día) con su marca CORRECCION (anulada), IMT ANULADO con su marca ANULACION, control anulado, autoextubación y extubación accidental (evolución y celular) |
| (fantasma) | sin ficha | Control y KTM del celular de una cama de prueba sin ficha en el RCE, y un control sin PATIENT_ID: no cuentan y se avisan |

En la evolución no hay estado «anulado»: anular un evento BORRA sus columnas (svc_evoluciones.gs `anularEvento`), así
que en la planilla no queda nada que contar; por eso las anulaciones del juego están en el celular.

`INDICADORES_HISTORICO` trae agosto y septiembre (tendencia). Nombres, RUT y correos son inventados
(`@inventado.test`, `pid-inventado-…`).
