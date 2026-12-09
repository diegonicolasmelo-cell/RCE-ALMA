# Kaptus TENS · Montaje paso a paso

Lista corta para montar el servicio la primera vez. El detalle de cada paso está en `LEEME-MONTAJE.txt`.

**Reglas mientras montas**

- Las llaves no se escriben en el chat, en un correo ni en un archivo del repositorio. Se copian a tu gestor de
  contraseñas.
- Sin el visto bueno de la jefatura (P06 del PRD) no se cargan pacientes reales: la etapa A y la B usan el censo de
  ensayo, con datos inventados.
- Cada comando de copiar deja el archivo en el portapapeles; después se pega en el editor de Apps Script con ⌘V. El
  `LANG=en_US.UTF-8` delante de `pbcopy` es necesario: sin él, en una terminal sin idioma UTF-8 las tildes llegan
  dañadas («L√≥gica»). Al pegar, revisa que el editor muestre «Lógica» y «·» bien escritos.

## Etapa A · El servicio de TENS (unos 20 minutos)

- [ ] **A1.** Crea una planilla nueva en Google Sheets llamada «Kaptus TENS - Datos». Ábrele Extensiones → Apps Script.
- [ ] **A2.** En Configuración del proyecto, zona horaria «(GMT-03:00) Santiago».
- [ ] **A3.** Copia `Codigo.gs` y pégalo en el archivo `Codigo.gs` del editor, reemplazando todo:

```bash
cd /Users/manuelfuentes/Developer/RCE-ALMA && git fetch origin && git show origin/develop:backend/tens-apps-script/Codigo.gs | LANG=en_US.UTF-8 pbcopy
```

- [ ] **A4.** Crea un archivo de secuencia de comandos llamado `Logica`, copia `Logica.gs` y pégalo:

```bash
cd /Users/manuelfuentes/Developer/RCE-ALMA && git show origin/develop:backend/tens-apps-script/Logica.gs | LANG=en_US.UTF-8 pbcopy
```

- [ ] **A5.** Guarda, vuelve a la planilla y recárgala. En el menú «Kaptus TENS» elige «Preparar hojas» y acepta los
  permisos. Deben aparecer las hojas REGISTROS, ARCHIVO, CENSO, CENSO_ENSAYO, DOTACION, SESIONES, CONFIG, AUDITORIA y
  PERTENENCIAS. (En una planilla ya montada: pegar Logica.gs y Codigo.gs nuevos y correrlo de nuevo solo agrega
  PERTENENCIAS.)
- [ ] **A6.** «Kaptus TENS» → «Crear llave de la unidad». Se muestra una sola vez: guárdala en tu gestor de contraseñas.
- [ ] **A7.** En DOTACION escribe tu propia fila (correo, nombre, turno, rol `COORDINACION`, estado `ACTIVA`). Luego
  «Kaptus TENS» → «Activar persona (código)» con tu correo y anota el código.
- [ ] **A8.** En CENSO_ENSAYO escribe dos o tres camas inventadas (`pid-01`, cama 1, una fecha de ingreso, M o F, una
  edad). Luego «Kaptus TENS» → «Instalar refresco del censo (cada minuto)». Al minuto la hoja CENSO debe tener esas
  camas, con rango de edad y sin la edad exacta.
- [ ] **A9.** Implementar → Nueva implementación → Aplicación web, «Ejecutar como: Yo», «Quién tiene acceso: Cualquier
  usuario» (en algunas pantallas dice «Cualquier persona»). Guarda la dirección que termina en `/exec`.

## Etapa B · Comprobar que responde (5 minutos)

- [ ] **B1.** Prueba de humo desde la app Terminal (no con `!` en el chat de Claude: ahí el comando no puede pedirte
  nada y se detiene). Reemplaza la dirección por la tuya; la llave la pide el propio comando y no se ve al pegarla ni
  queda en el historial. No entra con ningún PIN ni crea registros. Deben salir tres líneas `OK`:

```bash
cd /Users/manuelfuentes/Developer/RCE-ALMA && git fetch origin -q && read -rs "TENS_LLAVE?Pega la llave y presiona Enter: " && echo && git show origin/develop:scripts/tens-probar-servicio.cjs | TENS_URL='PEGA_AQUI_LA_DIRECCION_EXEC' TENS_LLAVE="$TENS_LLAVE" node - ; unset TENS_LLAVE
```

- [ ] **B2.** Abre la app en tu computador. El primer comando cambia el clon a `develop`; si tenías otra rama abierta
  ahí, vuelves a ella al terminar con `git switch -`:

```bash
cd /Users/manuelfuentes/Developer/RCE-ALMA && git switch develop && git pull
```

```bash
cd /Users/manuelfuentes/Developer/RCE-ALMA && npm run dev:tens
```

  En la dirección que muestre, entra a `/tens/`. Toca «Soy coordinación: armar el enlace», pega la dirección `/exec` y
  la llave, y toca «Conectar este equipo».
- [ ] **B3.** Toca «Primer ingreso (tengo un código)» y escribe tu correo, el código de A7 y un PIN. Si perdiste el
  código, repite «Activar persona (código)»: sale uno nuevo y el anterior deja de servir. Deben verse las camas de CENSO_ENSAYO.
- [ ] **B4.** Anota una diuresis de 350 mL. En la planilla, la hoja REGISTROS debe tener una fila nueva con tu correo
  como autor, y la app debe decir «Al día».

Si B1 falla con `LLAVE`, la llave pegada no es la de A6. Si falla con `RED` o `RESPUESTA_NO_JSON`, la implementación de
A9 no quedó con acceso «Cualquier usuario» o la dirección no es la que termina en `/exec`.

## Etapa C · El puente del censo real (unos 20 minutos)

Solo cuando A y B funcionen y tengas el visto bueno de la jefatura.

- [ ] **C1.** En script.google.com crea un proyecto nuevo (no desde una planilla) llamado «Kaptus TENS - Puente del
  censo». No lo compartas con nadie. Zona horaria «(GMT-03:00) Santiago».
- [ ] **C2.** Pega `Logica.gs` en un archivo `Logica` (el mismo comando de A4) y `Censo.gs` en un archivo `Censo`:

```bash
cd /Users/manuelfuentes/Developer/RCE-ALMA && git show origin/develop:backend/tens-apps-script/Censo.gs | LANG=en_US.UTF-8 pbcopy
```

- [ ] **C3.** En Propiedades del script carga UN camino:
  - Planilla directa: `ORIGEN` = `PLANILLA` y `RCE_PLANILLA_ID` = el identificador de la planilla del RCE.
  - Llave existente: `ORIGEN` = `LLAVE`, `RCE_URL` = la dirección del servicio del RCE y `RCE_LLAVE` = la llave de la app
    de Kaptus. Los dos valores están en tu enlace de conexión de Kaptus.
- [ ] **C4.** Ejecuta `nuevaLlaveLectura` y guarda la llave que aparece en el registro de ejecución.
- [ ] **C5.** Ejecuta `probarCenso`. Debe decir estado `OK` y cuántas camas ocupadas hay, sin datos de pacientes.
- [ ] **C6.** Activadores → agrega `refrescarCenso`, por tiempo, cada minuto.
- [ ] **C7.** Implementar → Aplicación web, «Ejecutar como: Yo», «Cualquier usuario». Guarda su dirección `/exec`.
- [ ] **C8.** En el proyecto de la planilla de TENS, Propiedades del script: `PUENTE_URL` y `PUENTE_LLAVE`. En la hoja
  CONFIG: `origenCenso` = `PUENTE`. Vuelve a instalar el refresco del censo desde el menú y publica una versión nueva.
- [ ] **C9.** Al par de minutos, la app debe mostrar las camas reales, con sexo y rango de edad, sin nombres.

Qué significa cada código de `probarCenso` y cómo volver al censo de ensayo: `LEEME-MONTAJE.txt`, sección «CENSO REAL».

## Lo que este montaje no deja listo

- **Teléfonos.** La app todavía no está publicada en un sitio: las etapas A a C se prueban en tu computador. Para los
  teléfonos falta decidir dónde se publica (P10 del PRD). Una vez publicada, el enlace se arma igual que en B2, desde
  la dirección publicada, con «Copiar enlace para los teléfonos».
- **Dotación.** Cargar a cada TENS en DOTACION y entregarle su código de activación en persona.
- **Decisiones del PRD:** horas de turno (P02), qué son «24 horas» (P03), catálogo y límites (P04), piloto (P09).
