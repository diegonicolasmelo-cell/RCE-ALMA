# Mudanza del RCE-KINE y de Kaptus de kinesiología al servidor Django — diseño

> **Cambio de destino (11-dic-2026, decisión de Manuel):** el servidor Django (Kaptus y todo el RCE) se despliega en
> la cuenta DirectAdmin nueva **`kaptus`** (dirección `kaptus.kaironda.com`, subdominio prestado de Kaironda desde el 11-dic-2026; alias SSH `kaptus-hosting`, `/home/kaptus`,
> mismo servidor `da006.servidoresph.com`, Python 3.13). Lo que este documento cuenta como comprobado en la cuenta
> FICLI (alias de SSH viejo, `kaptus.ficli.nexsecure.cl`) queda como registro de lo que se vio ese día; los pasos y
> nombres que siguen vigentes están en `servidor/despliegue/GUION.md` («Valores del host nuevo»).

Fecha: 9-dic-2026 · Estado: **borrador para aprobación de Manuel y de Diego** · Autor: Claude con Manuel

Amplía `2026-12-08-servidor-kaptus-django-design.md`, que dejaba Kine y el RCE fuera de alcance. Ese diseño
sigue vigente para Kaptus TENS; este documento cambia solo lo que se dice aquí de forma explícita.

Marcas: **(Manuel)** = lo dijo o lo decidió Manuel. **(propuesta)** = decisión mía que Manuel o Diego pueden
corregir. **(sin verificar)** = no se comprobó contra la realidad. Inventario de origen: lectura de
`diegonicolasmelo-cell/RCE-KINE` en `origin/main` (sello 7.22, 8-dic-2026) por RAG y subagente; nadie abrió la
planilla de producción ni corrió la batería para este diseño.

## 1. Para qué

Manuel (9-dic-2026): «pasar el RCE y Kaptus y todo lo que tenemos al nuevo servidor en Python framework
Django». Diego, dueño del RCE, está de acuerdo y es «el siguiente paso para crecer» (Manuel). El motivo es el
mismo del diseño del 8-dic: el uso va a crecer a toda la UCI y Apps Script con planillas no alcanza (tope de
ejecuciones simultáneas, candado en cada escritura, planillas que se ponen lentas al crecer).

Hoy hay **tres servicios en Apps Script** y **una sola planilla clínica**:

| Servicio | Dueño | Dónde | Quién lo usa |
|---|---|---|---|
| RCE-KINE (web de escritorio: evolución, camas, sábana, imprimibles, indicadores, REM, equipos, coordinación) | Diego | Proyecto «RCE KINE 3.0» `1MCWmlR4…`, implementación del equipo `AKfycbzVAFt…` | PC y tablets del hospital |
| Servidor del celular de Kaptus de kinesiología (`svc_movil.gs`, `svc_kaptus.gs`, `svc_pulse.gs`) | Diego | **El mismo** proyecto y la misma planilla | Teléfonos (app de GitHub Pages) |
| Kaptus TENS | Manuel | Apps Script propio + planilla de ensayo; **ya portado a Django** (`servidor/tens/`) | Nadie todavía (ensayo) |

Como el RCE y el servidor del celular escriben en la misma planilla, **se mudan juntos**.

## 2. Metas, fuera de alcance y lo que sería un fracaso

**Metas**

1. Que el RCE de escritorio, la app de Kaptus de kinesiología y Kaptus TENS hablen con un solo servidor
   Django y una sola base, sin cambio visible para quien está en turno salvo el ingreso con PIN (6.5).
2. **La base nueva sigue la lógica de la actual** (Manuel, 9-dic-2026: «la nueva base de datos de kinesiología
   tiene que seguir la lógica de la actual»). Mismas entidades, campos, reglas clínicas e indicadores que la
   planilla; el mismo principio que se usó con TENS. Toda diferencia se declara, se justifica y la aprueban
   Manuel y Diego (lista en 6.2). El mapa columna por columna está en
   `2026-12-09-mapa-datos-rce-kaptus-kine.md`.
   **Alcance (Manuel, 9-dic-2026):** «cuando este listo deberia ser la base de datos de cada uno de los
   elementos que guarda el RCE kine 3.0». Entra todo lo que el RCE persiste hoy: hojas, configuración, dotación,
   llaves, auditoría, archivo, indicadores históricos y lo que vive en Drive y en Propiedades del script. Lo que
   nombró antes (signos vitales, ventilación mecánica, oxigenoterapia, procedimientos, exámenes, pacientes y sus
   datos) son ejemplos, no el límite. El mapa trae una **tabla de cobertura** (elemento actual → destino en
   Django) sin filas vacías; lo que a juicio del diseño no debería mudarse figura ahí como excepción para que
   Manuel la decida (resueltas al final de 9). Las etapas de 7 llevan hasta ese destino completo.
3. Que cada número clínico (días de VM, fracaso de extubación, PVE, atenciones, REM) dé **lo mismo** que hoy, o
   que la diferencia esté declarada y aprobada por Diego.
4. Mudar los datos reales desde el 1-ago-2026 sin perder ni duplicar nada, con el traslado ensayado sobre
   copias antes.
5. Un corte que no interrumpa el turno y una vuelta atrás que tome minutos y no pierda nada.
6. Que lo pueda operar alguien más que quien lo construyó: guiones de despliegue, de corte, de vuelta atrás y
   de restauración, probados.
7. **Criterio de aceptación final** (Manuel, 9-dic-2026: «la prueba final es kaptus actual y que registre en
   RCE, idem a la funcion actual»). La app Kaptus de kinesiología, tal como la usa hoy el equipo, anota y eso
   queda registrado en el RCE igual que hoy: en `KAPTUS_CONTROLES` y `KAPTUS_EVENTOS`, en la sábana, en el
   prellenado de la evolución, con los traslados de cama, equipos y filtros que hoy aplica `desdeKaptus`, y con
   lo que baja de vuelta al teléfono. Para quien la usa no cambia nada: lo único que se le toca a la app es la
   dirección del servidor (`servidor.json`) y la llave nueva, que no se ven.
   **Cómo se prueba (propuesta):** el mismo guion de anotaciones (controles, eventos, ingreso, egreso, traslado,
   corrección, anulación, un registro subido tarde y uno repetido) se corre dos veces sobre la misma copia de
   datos: una contra Apps Script y otra contra Django. Se comparan lo que queda guardado, lo que muestra la
   pantalla del RCE y lo que recibe el teléfono, y debe dar lo mismo salvo las diferencias declaradas. Se
   corre en el ensayo general (etapa 4) y se repite en el corte (etapa 5, paso 5 de 7.1) con un teléfono real.

**Diferencia de fondo con Kaptus TENS:** el servidor de TENS no guarda ningún dato que identifique al paciente.
Este sí: «pacientes y sus datos» son nombre, RUT, edad y diagnóstico. Eso cambia la autorización del hospital,
dónde puede vivir la base, el cifrado, los respaldos y el acceso por perfil (3, 6.3, 6.5 y preguntas 1 y 5).

**Fuera de alcance**

- Rediseñar pantallas, reglas clínicas o el modelo de datos. Lo que se muda se muda como está; las mejoras van
  después.
- Reescribir la app del teléfono: sigue en React + TypeScript (diseño del 8-dic).
- Los dos servidores en internet y la copia de la UCI del diseño del 8-dic (etapas 3 y 4 de ese diseño): se
  aplican después, sobre el servidor ya con el RCE. Este diseño parte con un solo servidor.
- Arreglar los problemas de seguridad del backend de Kaptus revisados el 6-dic. Se resuelven solos al mudar
  (no se portan las funciones públicas sin guarda ni el acceso anónimo); no se arreglan antes en Apps Script.

**Sería un fracaso aunque «funcione» si…**

- se pierde o se duplica una evolución, un control o un evento en el traslado o en el corte;
- un indicador o el REM cambia sin que nadie lo haya declarado;
- el turno queda más de 20 minutos sin poder anotar (propuesta del tope);
- aparece un nombre o un RUT en claro donde no debe: un respaldo sin cifrar, el log, el repo, un correo, un
  LLM, una copia de ensayo olvidada;
- hay que volver atrás y no se puede, o volver pierde lo anotado en Django;
- un cambio que Diego hizo en Apps Script durante la mudanza se pierde;
- solo Manuel sabe levantarlo.

## 3. Condiciones que mandan

- **Datos clínicos reales con nombre y RUT** (Ley 19.628 y Ley 20.584). Decisión de Manuel (9-dic-2026):
  **nombre y RUT viven en el servidor Django, cifrados en la base y con cada acceso registrado** (de tres caminos:
  este; dejarlos en Google con Django solo con el número de episodio; o un servidor arrendado solo para el RCE).
  Antes de que entre el primer dato real hace falta el visto bueno de la jefatura sobre que esos datos salgan de
  Google (pregunta abierta 1; el diseño del 8-dic ya lo exigía para TENS).
- **Diego es el dueño del RCE**: de su repo, su planilla y su proyecto Apps Script. Aprueba cada etapa, el
  momento del corte y el cierre. Tiene acceso al **panel administrador de DirectAdmin** de la cuenta FICLI (en la cuenta `kaptus`, por comprobar)
  (Manuel, 9-dic-2026); no tiene SSH.
- **Diego sigue programando en Apps Script mientras tanto** (8-dic: «manda el celular», modo edición de
  coordinación, pautas IAAS, unir estadías). El servidor Django persigue un blanco que se mueve (6.9).
- **Hosting compartido** DirectAdmin (desde el 11-dic-2026, cuenta propia `kaptus`; antes, la cuenta FICLI): CloudLinux 9 con límites por cuenta (LVE; memoria y procesos sin
  leer), LiteSpeed + Passenger, MariaDB 11.4, cron de usuario, sin procesos de fondo permanentes, sin Docker.
  La cuenta FICLI aloja Kaironda y FICLI; la cuenta `kaptus` es solo de Kaptus y el RCE (mismo servidor). A veces se cae, incluso por periodos largos (Manuel).
- **Reglas de Manuel**: ramas `feature/…` desde `develop`, PR con checklist, despliegue con guion y respaldo,
  secretos los carga él, ensayo de toda migración sobre una copia antes de producción, copias de datos reales
  borradas al terminar.
- **Repos públicos**: ninguna llave, dirección secreta ni dato de paciente en el código ni en el historial.

## 4. Inventario de lo que se muda

### 4.1 Datos (planilla del RCE)

30 hojas en `v2/esquema.gs` más 8 `MOVIL_*`, `PAUTAS_APLICADAS` y `REM_28`. Las que importan:

| Grupo | Hojas | Notas para el modelo nuevo |
|---|---|---|
| Identidad y camas | `CAMAS_ESTADO` (93 col.), `ARCHIVO_PACIENTES` (44) | `PATIENT_ID` = **episodio** (un reingreso es otro). `RUT` = la persona; hoy solo en estas dos hojas. Cama 1–18; 19–20 de prueba. |
| Evoluciones | `EVOLUCIONES` (396 col.), `EVOLUCIONES_ARCHIVO` (igual) | Grano episodio × turno. La clave real es (episodio, `TURNO_KEY`); `ID_EVOLUCION` ya no es determinista. Todo análisis lee las dos. Copian `PAC_NOMBRE`. |
| Series y hitos | `TIMELINE`, `PROCEDIMIENTOS`, `REINTUBACIONES`, `EVALUACIONES`, `GSA_IMPORTADAS`, `CHECK_EQUIPOS` | Procedimientos también viven en `PROC_JSON` de la evolución: no sumar las dos. `REINTUBACIONES` copia el nombre. |
| Celular | `KAPTUS_CONTROLES`, `KAPTUS_EVENTOS`, `MOVIL_*` (8), `PAUTAS_APLICADAS` | De solo agregar: el estado vigente es la última fila. |
| Configuración y personas | `CONFIG`, `CATALOGOS`, `CAT_MATRICES`, `KINESIOLOGOS`, `PLANTILLAS_EVOLUCION`, `TURNOS` | Además hay estado en **Propiedades del script** (huellas de llaves, claves de coordinación, turnos asignados): se migra aparte. |
| Equipos | `VENTILADORES`, `MOVIMIENTOS_VM`, `FALLAS_VM`, `STOCK_EQUIPOS`, `MOVIMIENTOS_STOCK` | Las fallas tienen foto en Drive. |
| Reportes y operación | `INDICADORES_HISTORICO` (siembra manual previa al sistema), `ESTADISTICAS_REM`, `REM_28`, `ENTREGAS_TURNO`, `AUDIT_LOG`, `NOTIFICACIONES`, `SUGERENCIAS`, `IMPORTAR` | `AUDIT_LOG` se migra completo. |

Volumen: chico para una base de datos. Como máximo 36 evoluciones nuevas por día; del orden de 3.000 a 5.000
filas de evolución desde el 1-ago-2026 (estimación, sin verificar). **El reto es el esquema ancho y la
fidelidad, no el tamaño.**

### 4.2 Lógica del servidor

42 archivos `.gs` (unas 20.700 líneas), con un único despachador `api(accion, datos, token)` de unos 105 casos,
más las puertas HTTP del celular (`svc_movil.gs`: entrar, PIN, sincronizar, historias, inventario, pautas…;
`svc_kaptus.gs`: `desdeKaptus` y compañía; `svc_pulse.gs`: lectura con lista cerrada de campos). Orden de
importancia para portar: `esquema.gs`, `svc_evoluciones.gs`, `svc_camas.gs`, `dominio_texto.gs` +
`dominio_validacion.gs` + `dominio_calculos.gs`, `svc_indicadores.gs` / `svc_stats.gs` / `svc_rem.gs`,
`svc_movil.gs` + `svc_kaptus.gs` + `svc_pulse.gs`, `svc_entrega.gs`, `svc_equipos.gs` / `svc_eventos.gs`, el resto.
No se portan las herramientas de mantenimiento a mano (`mantenimiento*.gs`, `spike.gs`): se reemplazan por
comandos de Django cuando hagan falta.

### 4.3 Reglas clínicas

Turno lógico (Día 09–21, Noche 21–09, la madrugada pertenece a la noche anterior, fecha efectiva de la noche),
días de VM por bloques de 24 h con tramos por reintubación, VM ≠ VNI con matriz cerrada vía aérea × soporte,
extubación programada/accidental, fracaso ≤ 48 h, autoextubaciones, fuera de protocolo, PVE, atenciones
kinésicas, cambio de filtros HME/HEPA/sonda, pronación por ciclo, qué se hereda entre turnos, texto clínico
generado. **Varias viven dos veces** (servidor y `index.html`): turno lógico, días de VM, extubación, filtros
(cuatro lugares) y el texto. La matriz vía × soporte solo la impone la pantalla.

### 4.4 Imprimibles

Todos se arman **en el navegador**, dentro de `index.html` (sábana, entrega de turno, lista del día, hoja UCI
por paciente, hoja de filtros, PVE, APK, RHB, supervisión). Como la pantalla se conserva (5), se conservan
sin cambio. La única salida que hoy se escribe en la planilla es el **REM 28** (hoja `REM_28` con la plantilla
oficial).

### 4.5 Indicadores

Se calculan al vuelo (`calcularIndicadores`, `obtenerStats`, `generarREM`); no se guardan, salvo la siembra
manual `INDICADORES_HISTORICO`. Solo hay dos tareas programadas: respaldo diario a Drive (~3 AM) e importación
de gases desde PDF en Drive (~6:30). El análisis en Python de Manuel lee la base y debe coincidir con la app.

### 4.6 Dependencias de Google que no son la planilla

Drive (respaldos, PDF de gases, documentos de la unidad, fotos de fallas), Google Sign-In (hoy apagado:
`AUTH_DEV_MODE` abierto en marcha blanca, sin verificar el valor vivo), `CacheService`, `LockService`,
Propiedades del script.

## 5. Caminos considerados

**Cómo se hace la mudanza** (elegido por Manuel el 9-dic-2026: camino 2)

| Camino | Qué es | Por qué sí / por qué no |
|---|---|---|
| 1. Todo en un corte | Una noche se copia la planilla a Django y desde el turno siguiente todos escriben ahí. | Lo más simple de programar. Volver atrás exige devolver a mano a la planilla lo escrito en Django. Descartado. |
| **2. Primero leer, después escribir, con la planilla como espejo** | Django copia la planilla y sirve lo que solo lee mientras se compara todo; en un corte el RCE y Kaptus pasan a escribir en Django, que sigue copiando cada registro de vuelta a la planilla hasta que Diego cierre el paso. | **Elegido.** Volver atrás es reapuntar a Apps Script, que encuentra la planilla al día. Cuesta programar el espejo. |
| 3. Pieza por pieza, conviviendo | Kaptus escribe en Django, el RCE en la planilla, sincronía en ambos sentidos por meses. | Dos sistemas escribiendo sobre el mismo paciente: choques. Descartado. |

**La pantalla del RCE de escritorio (propuesta)**: no se reescribe. Se sirve `index.html` desde Django y se le
cambia solo la capa que llama al servidor: donde hoy usa `google.script.run.api(accion, datos, token)`, un
pequeño adaptador hace `fetch` al mismo `api` en Django con las mismas acciones y respuestas. Reescribirla en
plantillas de Django tiraría a la basura las 175 guardias y años de afinamiento clínico de la pantalla.

**Dónde viven nombre y RUT**: ver 3 (decisión de Manuel).

## 6. El diseño

### 6.1 Piezas

```
PC/tablets del hospital ──► index.html (servido por Django) ──► POST /rce/api  (acciones del RCE)
Teléfonos Kaptus kine   ──► app de GitHub Pages             ──► /movil/...     (contrato de svc_movil)
Teléfonos Kaptus TENS   ──► app de GitHub Pages             ──► /tens/...      (ya existe)
                                        │
                              Django en DirectAdmin `kaptus`
                    ┌───────────────────┴────────────────────┐
              base kaptus_kaptus (TENS, coordinación)  base kaptus_rce (clínico + identidad cifrada)
                                        │
                    cron cada minuto: copia desde la planilla (etapa de lectura)
                                      y espejo hacia la planilla (después del corte)
                                        │
                        Planilla del RCE en Google (de Diego) + Apps Script de hoy, intacto
```

Un solo proyecto Django (`servidor/`) con aplicaciones separadas (propuesta): `rce` (clínico, camas, archivo,
indicadores, REM, equipos), `identidad` (personas, nombre y RUT cifrados, registro de accesos), `movil`
(contrato del celular de kinesiología y Pulse), `tens` (ya existe), `coordinacion` (ya existe; se amplía),
`espejo` (copia desde y hacia la planilla). El clínico va en **una base aparte de la de TENS**, para que un
respaldo, un permiso o un error de una no toque la otra (propuesta).

### 6.2 Modelo de datos

**Regla:** una tabla por hoja, una columna por columna, con los mismos nombres del esquema de Diego
(`v2/esquema.gs`) y los mismos tipos. Las hojas de solo agregar (`EVALUACIONES`, `NOTIFICACIONES`,
`CHECK_EQUIPOS`, `KAPTUS_*`, `MOVIL_*`, `PAUTAS_APLICADAS`, `AUDIT_LOG`) siguen siendo de solo agregar, con el estado
vigente calculado igual que hoy. `CONFIG`, `CATALOGOS` y `CAT_MATRICES` siguen siendo tablas de configuración. Lo
que hoy vive en Propiedades del script pasa a una tabla de configuración protegida.

Sobre esa regla, el diseño **propone** estas diferencias. Cada una necesita el OK de Manuel y de Diego; la que no
lo tenga se descarta y se copia la planilla tal cual (pregunta abierta 2):

| # | Diferencia propuesta | Por qué | Si se rechaza |
|---|---|---|---|
| D1 | Nombre y RUT cifrados, y guardados **una sola vez** (en el episodio y en el archivo de pacientes), sin la copia de `PAC_NOMBRE` en cada evolución ni `NOMBRE` en reintubaciones. Hacia la pantalla y el espejo se entregan igual que hoy. | Menos copias de datos sensibles; lo pide la decisión de cifrar y registrar cada acceso. | Las copias se guardan cifradas en cada tabla. |
| D2 | Las 396 columnas de `EVOLUCIONES`: las que usan reglas, indicadores, REM y búsqueda como columnas propias; el resto en un campo JSON con las mismas claves. | Diego agrega columnas seguido; así una columna nueva no exige una migración de base. | 396 columnas reales (MariaDB lo soporta). |
| D3 | `EVOLUCIONES` y `EVOLUCIONES_ARCHIVO` en una sola tabla con una marca de archivada; el alta la cambia en una transacción. Hacia la pantalla se conserva la distinción. | Elimina la clase de errores de filas que quedaban en la hoja viva por un alta a medias (caso de la pronación, 6-ago). | Dos tablas, con traslado en el alta como hoy. |
| D4 | Restricción de unicidad (episodio, `TURNO_KEY`) en evoluciones. | Es la clave real de hoy; la base impide un duplicado. | Sin restricción, solo la regla del código. |
| D5 | Un rol que el sistema no reconoce **no entra**; hoy Kaptus Kine lo trata como kinesiólogo clínico (`fijarDotacion`). | Un TENS cargado por error en la dotación de Kine entraría a escribir evoluciones. | Se conserva el comportamiento de hoy. |

Filas huérfanas (evoluciones sin `PATIENT_ID`, episodios provisorios del celular `rce-<pid>` o «Sin nombre ·
cama N») se migran tal cual y quedan marcadas para que coordinación las resuelva; no se inventa a qué episodio
pertenecen.

### 6.3 Privacidad

- Nombre y RUT cifrados campo a campo con una llave del `.env`. La búsqueda por RUT (reingresos,
  `episodiosPorRut`) usa una huella con llave del RUT normalizado, no el RUT en claro (propuesta).
- **Registro de accesos**: cada respuesta que entrega nombre o RUT deja una fila con quién, cuándo, desde dónde y
  qué episodios (una fila por petición, no por campo). Coordinación y Diego pueden consultarlo.
- **Quién puede ver datos con nombre**: el equipo con sesión iniciada en la pantalla del RCE; los teléfonos
  según los interruptores de hoy (`KAPTUS_NOMBRES_CELULAR`, `KAPTUS_RUT_CELULAR`), con su valor vivo leído antes
  del corte, y **por defecto apagados si falta la fila** (hoy valen verdadero si falta: no se porta ese defecto).
  Pulse sigue con su lista cerrada de campos, sin nombre ni RUT.
- **Acceso de administración, dicho en voz alta**: quien entra al panel de DirectAdmin (Manuel y Diego) puede
  abrir la base y el `.env`, y por lo tanto leer nombre y RUT. Se acepta porque Diego es el dueño de los datos;
  queda escrito y no se esconde.
- Respaldos de la base clínica cifrados con la llave pública de age, como los de TENS, guardados fuera del
  servidor. Nunca se vuelca en claro fuera del servidor.
- Logs sin nombre ni RUT; los errores no devuelven el dato al cliente. Ninguna copia real va a un LLM, al repo
  ni al Mac de desarrollo (6.7).
- Conservación: el servidor no borra episodios ni auditoría. La ficha clínica se conserva por años según la
  norma (sin verificar el plazo exacto; pregunta abierta 5).

### 6.4 Contrato con la pantalla del RCE

- `POST /rce/api` con `{accion, datos, token}`, mismas acciones y mismas respuestas que `api.gs` de la versión
  que se congela para el corte (6.9). Cada acción se porta con **pruebas de paridad contra el oráculo**:
  `build/sim/sim_srv.js` corre los `.gs` reales de Diego en Node con hojas en memoria; se graban pares
  entrada → salida y Django tiene que dar lo mismo. Una diferencia no declarada es un defecto de Django, como en
  TENS (`servidor/LEEME.md`, «Diferencias deliberadas»).
- La batería de guardias de navegador del RCE (175 en `build/checks/`) se adapta para montar `index.html` contra
  Django en vez de contra el simulador. Las que prueban `.gs` con el simulador pasan a ser pruebas contra el
  servidor.
- El arranque deja de usar el formato «cohete» (lo exigía Apps Script).
- Lo que dependía de Google se reemplaza: candado (`LockService`) por transacciones y bloqueo de fila de la base;
  `CacheService` por la caché de Django **solo para lo no clínico** (regla dura de hoy: no cachear datos
  clínicos entre peticiones).

### 6.5 Cómo entra la gente

- Hoy la web del RCE está abierta a quien tenga el enlace (marcha blanca). Con nombre y RUT en un servidor de
  internet **eso no se porta** (propuesta): para entrar a la pantalla se usa correo + PIN, igual que en el
  teléfono, con la dotación unificada (`KINESIOLOGOS` + `MOVIL_USUARIOS`), una sesión por turno, bloqueo a los
  5 fallos y límite de intentos. La firma sale de la sesión, no del formulario. **Equipos compartidos
  (propuesta):** los PC y tablets los usan varias personas en el mismo turno, así que la sesión se cierra tras
  15 minutos sin uso, hay un botón visible «Cambiar de persona», y guardar una evolución pide el PIN si la
  sesión lleva más de 15 minutos sin uso; así una evolución nunca sale firmada por quien dejó el equipo. Es el único cambio visible para
  el turno. **Llega junto con el corte** (decisión mía; Manuel lo dejó a mi criterio el 9-dic): se programa solo
  en Django, no en el Apps Script que se va a dejar, y el equipo lo practica en el ensayo general de la etapa 4
  (pregunta abierta 3, la aprobación del ingreso en sí).
- Modo Coordinación: cuentas de Django con segundo factor, como en TENS (`coordinacion/`).
- **Permisos iguales a los de hoy** (detalle en la parte 2 del mapa de datos): en la web, cualquier kinesiólogo
  activo hace todo menos lo de coordinación; en el teléfono, `KINE_CLINICO` e `INTERNO` registran, `MEDICO` lee
  todo y escribe solo historia médica y APACHE II/SOFA/Charlson, `SUPERVISION` lee y escribe solo pautas IAAS, y
  `COORDINACION` corrige y anula. Las marcas `admin`, `tester` y `museo` y la llave de estación se conservan.
  Médico y supervisión no existen hoy en la web y no se agregan. No existe un perfil de jefatura. Única diferencia:
  D5.

### 6.6 Llaves por app

Cada cliente con su llave propia; ninguna sirve para otra cosa. Todas en el `.env`, las carga Manuel.

| Llave | Para qué | Notas |
|---|---|---|
| Llave de la app Kaptus kine | Teléfonos de kinesiología | Nueva; la de hoy no se reutiliza (estuvo en URL y en logs). |
| Llave de estación | PC del hospital para acciones de identidad del celular | Nueva. |
| Llave de la app TENS | Teléfonos TENS | Ya existe. |
| Llave de Pulse | Lectura de Pulse | Nueva, si Pulse sigue activo (`PULSE_ACTIVO`, sin verificar). |
| Sesiones de persona | Pantalla del RCE y teléfonos | Emitidas tras el PIN; se guarda su huella. |
| Llave de cifrado de identidad | Nombre y RUT en la base | Sin copia en el repo; con copia guardada por Manuel fuera del servidor (si se pierde, los nombres no se recuperan). |
| Llave de huella del RUT | Búsqueda por RUT | Distinta de la de cifrado. |
| Cuenta de servicio de Google | Copia desde y espejo hacia la planilla | Solo lectura hasta el corte; edición solo mientras dure el espejo. Diego le comparte la planilla. |
| Llave del importador de gases | Recibir gases del laboratorio (6.8) | Solo puede escribir gases. |
| `SECRET_KEY`, pimienta de PIN, base de datos | Django | Por base: la clínica con usuario propio. |

Desaparecen: la llave de Kaptus que hoy vive en el puente del censo de TENS (el censo pasa a ser una consulta
interna) y las Propiedades del script.

### 6.7 Migración de datos, ensayada

1. **Programa de traslado** (comando de Django): lee una **copia** de la planilla (Google Sheets → copia de
   la planilla hecha por Diego o por la cuenta de servicio) y carga la base. Es repetible: correrlo dos veces da
   el mismo resultado.
2. **Comprobaciones automáticas** después de cada corrida, que deben dar exacto:
   - filas por hoja y por episodio;
   - una huella por episodio con sus evoluciones;
   - indicadores de cada mes desde agosto y el REM de cada mes, calculados por Apps Script (sobre la planilla)
     y por Django (sobre la base);
   - censo de camas idéntico;
   - lista de huérfanas y de diferencias declaradas.

   «Lo que da Apps Script» se obtiene corriendo el simulador (`build/sim/sim_srv.js`, los `.gs` reales de Diego)
   **en el servidor**, sobre la misma copia, con el Node que ya usa Kaironda en la cuenta (propuesta; sin
   verificar que su versión sirva). Así los datos reales no salen del servidor.
3. **Dónde se ensaya**: en el propio servidor, en una base de ensayo `kaptus_rce_ensayo` (el panel antepone `kaptus_`), nunca en el Mac
   (propuesta). En el Mac solo se trabaja con datos inventados y con el simulador. La base de ensayo se borra al
   terminar cada ensayo y queda escrito que se borró.
4. **Cuántas veces**: al menos tres corridas limpias seguidas sobre copias de días distintos antes del corte;
   la última, la noche anterior.
5. **Con copias reales desde ya** (Manuel, 9-dic-2026: «ensaya con una copia de lo que ya están escribiendo el
   RCE y Kaptus»). Los ensayos usan copias de la planilla real, solo dentro del servidor, en la base de ensayo, y
   se borran al terminar. El visto bueno de la jefatura sigue siendo condición para la etapa 3 (copia viva y uso
   en turno).
6. El SQL o los comandos que cambien datos reales pasan primero por el ensayo; si el ensayo falla, no tocan
   producción.

### 6.8 Etapa de lectura y espejo

- **Copia desde la planilla** (cron cada minuto): trae las hojas vivas (`CAMAS_ESTADO`, `EVOLUCIONES`,
  `KAPTUS_*`, `MOVIL_*`, `TIMELINE`, `REINTUBACIONES`) y una copia completa de noche. Usa el mismo programa de
  traslado. Antes de fijar la frecuencia se mide cuánto pesa leer esas hojas (sin verificar).
- Con la copia, Django ya puede servir lo que solo lee: **el censo para Kaptus TENS** (reemplaza al puente),
  los indicadores y el REM de comprobación, y un informe diario de paridad para Manuel y Diego.
- **Espejo hacia la planilla** (después del corte): cada escritura en Django deja una tarea en una cola; el cron
  la escribe en la planilla con el esquema de Diego, en el mismo orden. Se mide el atraso de la cola; **volver
  atrás exige la cola vacía**. El espejo escribe las columnas que Apps Script necesita para seguir funcionando,
  nombre incluido.
- **Gases del laboratorio**: siguen llegando como PDF a Drive. Un Apps Script chico (de la cuenta de Diego) los
  lee como hoy y los envía a Django con su llave; nada más (propuesta). Documentos de la unidad y fotos de
  fallas: quedan en Drive y Django guarda el enlace (propuesta).
- **Análisis en Python de Manuel** (propuesta): deja de leer la planilla y lee una exportación sin nombre ni RUT
  que Django genera bajo pedido, con las mismas columnas; así puede seguir corriendo en el Mac.
- **REM 28**: Django genera la planilla Excel con la plantilla oficial para descargar, en vez de una hoja dentro
  de la planilla (propuesta).

### 6.9 Cambios de Diego durante la mudanza

- Hasta la etapa 3, cada cambio que Diego publica en Apps Script se anota en una lista con su commit; las
  pruebas de paridad corren contra los `.gs` de `main` de Diego, así que un cambio no portado aparece como
  prueba roja.
- **Congelamiento**: desde dos semanas antes del corte, Diego no publica cambios al RCE salvo urgencias
  clínicas, y esas se portan a Django el mismo día (propuesta; a acordar con Diego).
- Después del corte, los cambios se hacen en Django. El Apps Script queda en la versión congelada como vuelta
  atrás.
- **Dónde vive el código y quién lo mantiene.** La app de Kaptus de kinesiología está en el repo de Diego
  `diegonicolasmelo-cell/RCE-ALMA`, con escritura para Manuel (Manuel, 9-dic-2026); el servidor Django está en el
  fork de Manuel de ese mismo repo (`servidor/`). Diego programa con Claude, así que el lenguaje no es barrera
  (Manuel). Propuesta: el RCE en Django se construye en `servidor/` del fork, con Diego como colaborador con
  escritura y aprobando todo PR que toque lo clínico; antes del corte, `servidor/` llega al repo de Diego por PR,
  junto a la app, y desde ahí lo mantienen los dos. El despliegue sigue con guion y llave restringida, sin SSH
  para Diego (diseño del servidor, 9-dic). Si la app se muda a otro repo, como anuncia el `CLAUDE.md` de Diego,
  `servidor.json` y el contrato van con ella; cada cambio de contrato entra a la lista de arriba.

### 6.10 Cómo encuentran el servidor los teléfonos y los PC

- **PC**: la dirección que el equipo abre hoy es el `/exec` del Apps Script. En el corte, Diego publica una
  versión nueva cuya página solo redirige a Django. Volver atrás es volver a publicar la versión congelada en la
  misma implementación (minutos; ya lo hace hoy). Los PC no necesitan configuración.
- **Teléfonos (propuesta)**: la app lee al arrancar, y cada cierto tiempo, un archivo chico publicado junto a la
  app (`servidor.json`) con la lista de direcciones. Cambiarlo es un PR; volver atrás es revertirlo. Así no hay
  que mandar un enlace nuevo a cada teléfono. Encaja con la lista de direcciones del diseño del 8-dic. Como la
  app guarda en el teléfono y sincroniza cuando puede, unos minutos sin servidor no pierden nada.

## 7. Etapas

| Etapa | Qué se entrega | Cómo se sabe que está |
|---|---|---|
| 0. Acuerdos | Visto bueno escrito de Diego a este diseño; visto bueno de la jefatura para datos con nombre fuera de Google; fecha tentativa de corte | Por escrito. Sin esto, nada real entra a Django |
| 1. Medir el hosting | Desde un PC y una tablet del hospital, abrir `https://kaptus.kaironda.com/salud` (la red del hospital podría bloquear un dominio que no es de Google; si lo bloquea, el camino de DirectAdmin no sirve). Prueba de carga con datos inventados: 25 personas a la vez guardando evoluciones y sincronizando teléfonos, más Kaironda funcionando; lectura de los límites de la cuenta en el panel | Respuestas bajo 1 s en el 95 % de las peticiones y sin errores por límite de procesos o memoria. Si no, se sube de plan o se pasa a un VPS antes de seguir (7.2) |
| 2. Modelo y traslado | Modelo de datos, programa de traslado y comprobaciones; tres ensayos limpios sobre copias | Comprobaciones exactas; base de ensayo borrada |
| 3. Lectura | Copia cada minuto; censo de TENS desde Django (se retira el puente); informe diario de paridad | Dos semanas de informes sin diferencias no declaradas |
| 4. Contrato | Acciones del RCE, del celular y de Pulse en Django; `index.html` servido por Django con el adaptador; batería de guardias contra Django; app de Kaptus lee `servidor.json`; ensayo general con una copia; el equipo practica el ingreso con PIN en el ensayo | Paridad completa contra el oráculo; ensayo general del corte y de la vuelta atrás sobre la copia, con Diego mirando; la prueba final de la meta 7 da lo mismo contra Apps Script y contra Django |
| 5. Corte | El guion de 7.1, en el día y la hora acordados con Diego | Un teléfono real con la app Kaptus de hoy anota y queda en el RCE como antes (meta 7); sin pérdidas; espejo al día |
| 6. Estabilización | Espejo encendido; informe diario de paridad; arreglos | Cuatro semanas sin volver atrás y Diego da el paso por cerrado |
| 7. Cierre | Espejo apagado; planilla congelada como copia de solo lectura; Apps Script archivado; copias de ensayo borradas | Lo decide Diego |
| Después | Lo pendiente del diseño del 8-dic (segundo servidor, copia en la UCI) y las mejoras que la mudanza deja fáciles (una sola implementación de cada regla clínica) | — |

Cada etapa con su plan y su PR. Las etapas 1 y 2 pueden avanzar en paralelo.

### 7.1 El corte, paso a paso (propuesta)

Hora: un día hábil a media mañana o media tarde, lejos de las 09:00 y las 21:00, con Manuel y Diego
disponibles. Tope: 20 minutos sin escribir.

1. Día anterior: tercer ensayo limpio; respaldo completo de la planilla (copia de Google) y de la base.
2. Hora H: Diego enciende el modo de solo lectura del RCE (un interruptor que se agrega en la etapa 4 si no
   existe; sin verificar). Frena **todas** las escrituras: la pantalla, `svc_movil.gs` y `svc_kaptus.gs`. A los
   teléfonos les responde `OCUPADO_REINTENTAR`, que la app ya trata como «reintentar después» y deja el registro
   en su cola (propuesta; comprobar en la app en la etapa 4 que de verdad no lo descarta). La pantalla sigue
   mostrando todo.
3. Traslado final y comprobaciones. Si una no da exacto: se apaga el solo lectura y se sigue en Apps Script.
   Fin.
4. Se publica `servidor.json` con Django y la versión que redirige los PC.
5. Un kinesiólogo guarda una evolución real y un teléfono sincroniza; se ve en la sábana y en la planilla
   (espejo).
6. Se avisa al equipo.

**Vuelta atrás** (en cualquier momento de la estabilización, decisión de Diego o Manuel): poner Django en solo
lectura, esperar la cola del espejo vacía, reponer `servidor.json` y la versión congelada del Apps Script, y
apagar el solo lectura del RCE. Lo que Django guarda fuera de las filas y en Apps Script vive en Propiedades del
script (turnos asignados, claves de coordinación, huellas de llaves) **no vuelve solo** (propuesta): coordinación
reasigna los turnos del día y las claves cambiadas después del corte vuelven a ser las de antes; queda en el
guion de vuelta atrás. Criterios para volver sin discutir: una evolución perdida o duplicada, un
indicador que cambia sin declarar, el servidor caído más de 20 minutos, o una fuga de identidad.

### 7.2 Capacidad del hosting compartido

- La carga es chica en datos (decenas de escrituras por turno) pero puntiaguda: todos guardan cerca del cambio
  de turno y los teléfonos sincronizan cada minuto. Lo que puede faltar es **procesos simultáneos y memoria**
  del LVE, compartidos con Kaironda.
- Lo de la etapa 1 decide. Si no alcanza, el mismo código corre en un VPS con Docker (ya previsto en el diseño
  del 8-dic). Esa decisión se toma **antes** de mudar datos reales, no después.
- Las tareas de cada minuto (copia, espejo, censo) corren por cron, con candado para que no se monten, y se
  vigila su duración.
- Respaldo diario cifrado de las dos bases; restauración de la base clínica ensayada antes del corte.

## 8. Lo que decide quien construye

- Estructura interna de las aplicaciones de Django, nombres de tablas y de comandos.
- Qué columnas exactas van como campos propios y cuáles en el JSON, dentro de la regla de 6.2.
- Biblioteca de cifrado y forma de la huella del RUT.
- Forma exacta de la cola del espejo y del informe de paridad.
- Cómo se graban los pares del oráculo y cómo se adaptan las guardias de navegador.
- Herramienta de prueba de carga.

## 9. Preguntas abiertas

1. ¿Quién de la jefatura o del hospital autoriza que datos con nombre y RUT vivan fuera de Google, y lo dará por
   escrito? Sin eso la etapa 3 no puede copiar datos reales.
2. ¿Aprueban Manuel y Diego las diferencias D1 a D4 del modelo de datos (6.2), o se copia la planilla tal
   cual?
3. El ingreso con correo + PIN en la pantalla del RCE de escritorio (6.5) cambia la rutina del equipo. ¿Lo
   aprueban Manuel y Diego?
4. ¿Diego acepta el congelamiento de dos semanas antes del corte (6.9)?
5. ¿Qué plazo de conservación exige el hospital para estos registros?
6. ¿Pulse sigue en uso, o se retira en la mudanza?
Respondidas el 9-dic-2026: excepciones de la cobertura (abajo), ensayos con copias reales (6.7), repo y mantención (6.9), cuándo llega el ingreso
con PIN (6.5) y dueño del repo de la app (6.9).

**Excepciones de la tabla de cobertura** (parte 4 del mapa de datos). No se mudan las llaves, secretos y cachés,
la hoja temporal `_llaves_para_rce`, la cola `MOVIL_PENDIENTES_RCE` (se vacía antes) ni los respaldos de Drive
(los reemplaza el respaldo del servidor; se guarda el último como respaldo de la mudanza): decisión mía, porque no
son datos clínicos. Aprobadas por Manuel el 9-dic-2026: `TURNOS` e `IMPORTAR` se revisan y, si están vacías, no se
mudan; `REM_28` se regenera desde los datos y cada REM mensual emitido se guarda como archivo; de los PDF de gases
se guardan solo los valores, como hoy, y los PDF quedan en Drive.
