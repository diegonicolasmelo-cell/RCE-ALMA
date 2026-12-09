# Mudanza del RCE-KINE y de Kaptus de kinesiología al servidor Django — diseño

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
2. Que cada número clínico (días de VM, fracaso de extubación, PVE, atenciones, REM) dé **lo mismo** que hoy, o
   que la diferencia esté declarada y aprobada por Diego.
3. Mudar los datos reales desde el 1-ago-2026 sin perder ni duplicar nada, con el traslado ensayado sobre
   copias antes.
4. Un corte que no interrumpa el turno y una vuelta atrás que tome minutos y no pierda nada.
5. Que lo pueda operar alguien más que quien lo construyó: guiones de despliegue, de corte, de vuelta atrás y
   de restauración, probados.

**Fuera de alcance**

- Rediseñar pantallas o reglas clínicas. Lo que se muda se muda como está; las mejoras van después.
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
  momento del corte y el cierre. Tiene acceso al **panel administrador de DirectAdmin** de la cuenta FICLI
  (Manuel, 9-dic-2026); no tiene SSH.
- **Diego sigue programando en Apps Script mientras tanto** (8-dic: «manda el celular», modo edición de
  coordinación, pautas IAAS, unir estadías). El servidor Django persigue un blanco que se mueve (6.9).
- **Hosting compartido** DirectAdmin FICLI: CloudLinux 9 con límites por cuenta (LVE; memoria y procesos sin
  leer), LiteSpeed + Passenger, MariaDB 11.4, cron de usuario, sin procesos de fondo permanentes, sin Docker.
  La misma cuenta aloja Kaironda y FICLI. A veces se cae, incluso por periodos largos (Manuel).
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
                              Django en DirectAdmin FICLI
                    ┌───────────────────┴────────────────────┐
              base ficli_kaptus (TENS, coordinación)   base ficli_rce (clínico + identidad cifrada)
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

- **Persona** (RUT, nombre, sexo, fecha de nacimiento) y **Episodio** (persona, cama, ingreso, egreso,
  códigos). Nombre y RUT **solo aquí**, cifrados. No se repiten en evoluciones ni reintubaciones: donde la
  planilla copia `PAC_NOMBRE` o `NOMBRE`, Django lo obtiene del episodio. Al espejar hacia la planilla se
  rellenan esas columnas para que Apps Script siga funcionando igual.
- **Evolución**: una fila por (episodio, turno), con restricción de unicidad. Las columnas que usan las reglas,
  los indicadores, el REM y la búsqueda van como campos propios; las demás de las 396 van en un campo JSON con
  las mismas claves del esquema (propuesta). Así el contrato con la pantalla queda igual y una columna nueva de
  Diego no exige una migración de base. Las columnas que van como campos propios se fijan con la lista
  `_CAMPOS_INDICADORES` y las de REM, estadística y búsqueda.
- Hojas de solo agregar (`EVALUACIONES`, `NOTIFICACIONES`, `CHECK_EQUIPOS`, `KAPTUS_*`, `MOVIL_*`,
  `PAUTAS_APLICADAS`, `AUDIT_LOG`) → tablas de solo agregar, con el estado vigente calculado.
- **El archivo deja de ser un traslado de filas**: `EVOLUCIONES_ARCHIVO` y las vivas son la misma tabla; el alta
  cierra el episodio en una sola transacción. El contrato hacia la pantalla conserva la distinción.
- `CONFIG`, `CATALOGOS`, `CAT_MATRICES` → tablas editables desde coordinación.
- Filas huérfanas (evoluciones sin `PATIENT_ID`, episodios provisorios del celular `rce-<pid>` o «Sin nombre ·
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
  norma (sin verificar el plazo exacto; pregunta abierta 4).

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
  5 fallos y límite de intentos. La firma sale de la sesión, no del formulario. Es el único cambio visible para
  el turno, y por eso se activa **antes** del corte, en la etapa 3, para que el equipo se acostumbre con el
  sistema viejo todavía detrás (pregunta abierta 2).
- Modo Coordinación: cuentas de Django con segundo factor, como en TENS (`coordinacion/`).
- Roles del teléfono iguales a los de hoy: `KINE_CLINICO`, `COORDINACION`, `INTERNO`, `MEDICO` (solo lectura),
  `SUPERVISION`, aplicados en el servidor.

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
3. **Dónde se ensaya**: en el propio servidor, en una base de ensayo `ficli_rce_ensayo`, nunca en el Mac
   (propuesta). En el Mac solo se trabaja con datos inventados y con el simulador. La base de ensayo se borra al
   terminar cada ensayo y queda escrito que se borró.
4. **Cuántas veces**: al menos tres corridas limpias seguidas sobre copias de días distintos antes del corte;
   la última, la noche anterior.
5. El SQL o los comandos que cambien datos reales pasan primero por el ensayo; si el ensayo falla, no tocan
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
- La app de Kaptus de kinesiología se muda a un repo nuevo (anunciado en el `CLAUDE.md` de main de Diego).
  Ese repo pasa a hablar con Django en la etapa 4; mientras tanto, cada cambio de contrato también entra a la
  lista.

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
| 1. Medir el hosting | Prueba de carga con datos inventados: 25 personas a la vez guardando evoluciones y sincronizando teléfonos, más Kaironda funcionando; lectura de los límites de la cuenta en el panel | Respuestas bajo 1 s en el 95 % de las peticiones y sin errores por límite de procesos o memoria. Si no, se sube de plan o se pasa a un VPS antes de seguir (7.2) |
| 2. Modelo y traslado | Modelo de datos, programa de traslado y comprobaciones; tres ensayos limpios sobre copias | Comprobaciones exactas; base de ensayo borrada |
| 3. Lectura | Copia cada minuto; censo de TENS desde Django (se retira el puente); informe diario de paridad; ingreso con PIN en la pantalla de hoy | Dos semanas de informes sin diferencias no declaradas; el equipo ya entra con PIN |
| 4. Contrato | Acciones del RCE, del celular y de Pulse en Django; `index.html` servido por Django con el adaptador; batería de guardias contra Django; app de Kaptus lee `servidor.json`; ensayo general con una copia | Paridad completa contra el oráculo; ensayo general del corte y de la vuelta atrás sobre la copia, con Diego mirando |
| 5. Corte | El guion de 7.1, en el día y la hora acordados con Diego | Se anotó en Django sin pérdidas; espejo al día |
| 6. Estabilización | Espejo encendido; informe diario de paridad; arreglos | Cuatro semanas sin volver atrás y Diego da el paso por cerrado |
| 7. Cierre | Espejo apagado; planilla congelada como copia de solo lectura; Apps Script archivado; copias de ensayo borradas | Lo decide Diego |
| Después | Lo pendiente del diseño del 8-dic (segundo servidor, copia en la UCI) y las mejoras que la mudanza deja fáciles (una sola implementación de cada regla clínica) | — |

Cada etapa con su plan y su PR. Las etapas 1 y 2 pueden avanzar en paralelo.

### 7.1 El corte, paso a paso (propuesta)

Hora: un día hábil a media mañana o media tarde, lejos de las 09:00 y las 21:00, con Manuel y Diego
disponibles. Tope: 20 minutos sin escribir.

1. Día anterior: tercer ensayo limpio; respaldo completo de la planilla (copia de Google) y de la base.
2. Hora H: Diego enciende el modo de solo lectura del RCE (un interruptor que se agrega en la etapa 4 si no
   existe; sin verificar). La pantalla sigue mostrando todo. Los teléfonos siguen anotando y guardan en cola.
3. Traslado final y comprobaciones. Si una no da exacto: se apaga el solo lectura y se sigue en Apps Script.
   Fin.
4. Se publica `servidor.json` con Django y la versión que redirige los PC.
5. Un kinesiólogo guarda una evolución real y un teléfono sincroniza; se ve en la sábana y en la planilla
   (espejo).
6. Se avisa al equipo.

**Vuelta atrás** (en cualquier momento de la estabilización, decisión de Diego o Manuel): poner Django en solo
lectura, esperar la cola del espejo vacía, reponer `servidor.json` y la versión congelada del Apps Script, y
apagar el solo lectura del RCE. Criterios para volver sin discutir: una evolución perdida o duplicada, un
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
2. El ingreso con correo + PIN en la pantalla del RCE de escritorio (6.5) cambia la rutina del equipo. ¿Lo
   aprueban Manuel y Diego?
3. ¿Diego acepta el congelamiento de dos semanas antes del corte (6.9)?
4. ¿Qué plazo de conservación exige el hospital para estos registros?
5. ¿Pulse sigue en uso, o se retira en la mudanza?
