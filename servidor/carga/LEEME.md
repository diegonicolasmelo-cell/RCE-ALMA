# Prueba de carga: 80 personas a la vez

`carga-kaptus.cjs` simula 60 celulares (`/movil/exec`) y 20 PC (`/rce/`). Entra con cuentas de prueba, lee y
sincroniza colas vacías: **no escribe datos clínicos**. No guarda lo que responde el servidor. Se corta sola si
falla más del 5 % o si el 95 % tarda más de 5 s. Meta: el 95 % bajo 1 s y cero errores.

## Antes de correrla en el servidor (Manuel)

1. Acordar el día y la hora, y que nadie esté desplegando: la cuenta del hosting la comparten otras apps.
2. Crear 80 cuentas de prueba (correos inventados) con rol KINE_CLINICO, clave definida y, para las del PC, una fila
   activa en KINESIOLOGOS. Entregar el archivo `[{"correo","pin"}]` por un medio privado; no va al repo ni a Slack.
3. Puerta del celular abierta y, si el servidor pide llave de la app, la llave en la variable `CARGA_LLAVE`.
4. Tener a la vista el panel del hosting (CPU, memoria, procesos, conexiones) y mirar las apps vecinas con `vecinas.sh`.
5. Al terminar, desactivar las cuentas de prueba.

## Correrla, de menos a más

Se sube al escalón siguiente solo si el anterior cumple.

    node servidor/carga/carga-kaptus.cjs --url https://HOST --cuentas cuentas.json --celulares 8 --pc 2 --minutos 3
    node servidor/carga/carga-kaptus.cjs --url https://HOST --cuentas cuentas.json --celulares 30 --pc 10 --minutos 5
    node servidor/carga/carga-kaptus.cjs --url https://HOST --cuentas cuentas.json --celulares 60 --pc 20 --minutos 10 --salida resultado.json

`--rampa` son los segundos en que entran todos (120). Con 30 se prueba un cambio de turno apretado.

## Qué no mide

- Guardar datos clínicos con 80 personas a la vez: eso va contra una base de ensayo, no contra la de verdad.
- La red del hospital ni los teléfonos: todo sale de un solo computador.
- Con la base vacía, las respuestas pesan menos que con los pacientes trasladados: repetirla con la copia del ensayo.

## Todo en un comando

`node servidor/carga/prueba-80.cjs` crea las 80 cuentas por SSH (`@carga.invalid`), sube de 10 a 40 y 80 personas, y al final
siempre las borra. Necesita el alias `kaptus-hosting` y el OK de Manuel. En la bitácora quedan las líneas de ingreso.
