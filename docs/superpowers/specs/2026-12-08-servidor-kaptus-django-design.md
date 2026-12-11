# Servidor propio para Kaptus (Django + API) — diseño

> **Cambio de destino (11-dic-2026, decisión de Manuel):** el servidor Django (Kaptus y todo el RCE) se despliega en
> la cuenta DirectAdmin nueva **`kaptus`** (dirección `kaptus.kaironda.com`, subdominio prestado de Kaironda desde el 11-dic-2026; alias SSH `kaptus-hosting`, `/home/kaptus`,
> mismo servidor `da006.servidoresph.com`, Python 3.13). Lo que este documento cuenta como comprobado en la cuenta
> FICLI (alias de SSH viejo, `kaptus.ficli.nexsecure.cl`) queda como registro de lo que se vio ese día; los pasos y
> nombres que siguen vigentes están en `servidor/despliegue/GUION.md` («Valores del host nuevo»).

Fecha: 8-dic-2026 · Estado: **borrador para aprobación de Manuel** · Autor: Claude con Manuel

Marcas usadas en este documento: **(Manuel)** = lo dijo o lo decidió Manuel en la conversación.
**(propuesta)** = decisión mía que Manuel puede corregir. **(sin verificar)** = no se comprobó contra la realidad.

## 1. Para qué

El servicio de Kaptus corre hoy sobre Google Apps Script y planillas. Sirve para un equipo chico, pero el uso
va a crecer a toda la UCI: unas 22 personas usando a la vez, más de 80 cuentas, y una base que crece con cada
paciente (Manuel). Apps Script tiene un tope de ejecuciones simultáneas por cuenta dueña y hace fila en cada
escritura; las planillas tienen tope de celdas y se ponen lentas antes de llegar a él (sin verificar: cifras
exactas de las cuotas).

Se quiere un servidor propio que:

- aguante ese crecimiento con holgura;
- siga atendiendo aunque un servidor se caiga, sin que quien está en turno lo note (Manuel);
- tenga una copia viva de la base en un computador de la propia UCI, como la tenía el sistema antiguo en
  FileMaker (Manuel).

## 2. Qué existe hoy y qué se toca

- **Las apps del teléfono** son React + TypeScript, se instalan desde GitHub Pages y funcionan sin conexión:
  guardan en el teléfono y sincronizan cuando pueden. Los teléfonos usan datos móviles, no el wifi del
  hospital (Manuel). **No se reescriben.** Siguen en TypeScript y en GitHub Pages.
- **Lo que se reemplaza es el servicio**: el Apps Script y la planilla.
- **Kaptus TENS** (`src/tens/`, `backend/tens-apps-script/`, en `develop` del fork) es propio de Manuel, no está
  publicado para teléfonos y corre con un censo de ensayo. Es la primera pieza que se muda (Manuel aceptó
  partir por aquí).
- **Kaptus de kinesiología** usa el servicio del RCE KINE 3.0, que es de Diego y está en producción con
  pacientes reales. **No se toca en este diseño.**

El contrato actual de TENS, que el servidor nuevo debe respetar, está leído del código (`Logica.gs`,
`Codigo.gs`, `src/tens/datos/{api,sync,sesion,conexion,db}.ts`, `docs/prd/PRD_KAPTUS_TENS.md`). Resumen:

- Un solo punto de entrada: `POST` con JSON `{llave, accion, ...}`; responde siempre 200 con
  `{ok:true,…}` o `{ok:false,error:CODIGO}`. Acciones: `entrar`, `activar`, `sincronizar`, `salir`.
- Entrada en tres capas: llave de la unidad, persona (correo + PIN) y sesión con vencimiento (13 h en el
  código). Cinco fallos bloquean a la persona hasta que coordinación la desbloquee.
- Los registros son inmutables: corregir o anular crea un registro nuevo que apunta al anterior. El
  identificador lo genera el teléfono (uuid) y reenviar el mismo no duplica.
- La bajada usa un cursor con la hora de recepción **del servidor** (`recibidoEn`), tope 500 por vuelta.
- El censo llega completo en cada sincronización, **sin nombre, RUT, edad exacta ni diagnóstico**: solo
  identificador interno, cama, ingreso, sexo y rango de edad.
- La app guarda **una sola** dirección de servicio, que llega por un enlace `#config?u=…&a=…`.
- Los roles TENS y coordinación existen en la dotación pero el servicio no los aplica; coordinación opera
  desde el menú de la planilla.

## 3. Metas, fuera de alcance y lo que sería un fracaso

**Metas**

1. Un servidor Django que hable el mismo contrato que el Apps Script de TENS, de modo que la app cambie lo
   mínimo.
2. Dos servidores en internet intercambiables: el teléfono usa el que responda y ellos se ponen al día solos.
3. Una copia viva en el computador de la UCI.
4. Administración de coordinación (dotación, códigos de activación, desbloqueos, interruptor de solo lectura)
   en una pantalla web con permisos por rol, en vez del menú de la planilla.
5. Respaldos diarios cifrados y una restauración ensayada.

**Fuera de alcance (ahora)**

- Reescribir las apps en Python, o cambiar de dónde se instalan.
- Mudar el Kaptus de kinesiología o el RCE de escritorio de Diego. Será otro diseño, con Diego, cuando esto
  esté probado.
- Guardar nombre o RUT de pacientes en el servidor nuevo.
- Réplica de base de datos a nivel del motor entre servidores.

**Sería un fracaso aunque «funcione» si…**

- se pierde o se duplica un registro al cambiar de servidor;
- una persona en turno queda sin poder anotar porque un servidor está caído;
- aparece un nombre o un RUT en un servidor fuera del hospital sin su autorización;
- la llave del RCE de Diego sale del puente del censo;
- el sistema solo lo puede levantar quien lo construyó (sin guion de despliegue ni restauración probada).

## 4. Condiciones que mandan

- **Datos de pacientes de un hospital público.** Antes de que entre un solo dato real se necesita el visto
  bueno de la jefatura (el pendiente P06 de TENS) y saber qué exige el hospital sobre dónde pueden vivir los
  datos. Mientras tanto todo corre con el censo de ensayo.
- **El DirectAdmin de la cuenta FICLI a veces se cae, incluso por periodos largos** (Manuel). Es hosting
  compartido: corre Python, tiene bases sin límite (Manuel), pero no Docker ni réplica de base a nivel de
  motor (sin verificar en esa cuenta; es lo habitual).
- **El computador de la UCI está detrás de la red del hospital.** Los teléfonos, en datos móviles, no lo ven.
  Puede salir a internet a buscar datos; para recibir teléfonos necesitaría un túnel de salida autorizado por
  informática (sin verificar que la red lo permita).
- **Repos y reglas de Manuel:** ramas `feature/…` desde `develop`, PR con checklist, despliegue con guion y
  respaldo previo, secretos los carga Manuel.
- **Las apps son públicas** (GitHub Pages, repo público): ninguna llave ni dirección secreta puede ir dentro
  del código.

## 5. Caminos considerados

| Camino | Qué es | Por qué sí / por qué no |
|---|---|---|
| **1. Dos servidores iguales en internet + copia en la UCI** | El mismo Django en dos lugares, cada uno con su base (se parte con uno y la copia de la UCI; el segundo entra en la etapa 3). El teléfono habla con el que responda; los servidores intercambian registros cada minuto. | **Elegido.** Sirve con hosting compartido, no depende de permisos de la red del hospital para la continuidad y permite cambiar o sumar servidores sin rehacer nada. Cuesta programar y probar el intercambio. |
| 2. Principal en la UCI y copia afuera | El computador de la UCI manda. | Descartado: los teléfonos usan datos móviles y no llegan a ese computador. |
| 3. Un solo servidor arrendado con réplica de base clásica | Un VPS estable y la UCI como réplica del motor. | Descartado como diseño único: deja un solo punto de entrada para los teléfonos. Su parte buena (un principal estable) se incorpora al camino 1. |
| Seguir en Apps Script | No cambiar nada. | Descartado por el motivo del punto 1. |
| Reescribir todo en Django | App y servicio nuevos. | Descartado: se perdería el funcionamiento sin conexión y lo ya probado en turno. |

**Dónde corre cada servidor.** Manuel prefiere partir sin gastar dinero (8-dic-2026). Como los servidores
son intercambiables, el orden se puede cambiar después sin rehacer nada.

| Papel | Dónde | Cómo corre | Costo |
|---|---|---|---|
| Principal, al partir | DirectAdmin, cuenta `kaptus` (`kaptus.kaironda.com`; hasta el 11-dic-2026, la cuenta FICLI) | Python sin contenedor | Ya pagado |
| Copia viva | Computador de la UCI | Docker | $0 |
| Segundo en internet | **Se decide en la etapa 3** entre las opciones de abajo | Docker | $0 a ~US$7/mes |

Opciones para el segundo servidor en internet, vistas el 8-dic-2026 en las páginas públicas de cada proveedor:

| Opción | Costo | A favor | En contra |
|---|---|---|---|
| Servidor de Ivaldes en Santiago | $0 | En Chile, sin costo | Depende de un favor y de la disponibilidad de un tercero |
| Oracle Cloud «Always Free» | $0 | Hasta 2 máquinas chicas gratis; existe región «Chile Central (Santiago)» | Oracle puede retirar las máquinas gratis con poco uso (menos de 20 % de CPU y red en 7 días), y un servicio de este tamaño usa poco; hay avisos de falta de cupo; el registro pide tarjeta (sin verificar el detalle) y no se comprobó que Santiago se pueda elegir como región de la cuenta |
| Vultr, plan de 1 GB | US$5 a 6/mes, más 20 % si se activan respaldos automáticos | Tiene centro de datos en «Santiago - Chile»; estable y bajo control propio | Cuesta dinero; no se confirmó si Santiago tiene recargo ni si todos los planes baratos están allí; no incluye IVA |

Con la etapa 2 andando se mide cuánto se cae de verdad el DirectAdmin. Con ese dato se decide en la etapa 3
cuál de las tres opciones entra y cuál de los dos servidores queda de principal (propuesta).

## 6. El diseño

### 6.1 Piezas

```
Teléfonos (datos móviles; app instalada desde GitHub Pages)
      │  prueban el primero de su lista; si no responde, el siguiente
      ├──────────────►  Servidor A (principal, VPS Santiago)  ◄──┐
      │                                                           │ intercambio
      └──────────────►  Servidor B (segundo, DirectAdmin)  ◄──────┘ cada minuto
                                   ▲
                                   │ sale a buscar (solo salida)
                        Copia viva en el computador de la UCI

Censo: RCE de Diego → puente privado (Apps Script de Manuel) → cada servidor lo consulta por su cuenta
```

Un solo proyecto Django, el mismo código en los tres lugares. Lo que cambia entre ellos es configuración.

### 6.2 El contrato con la app

- El servidor expone **el mismo** `POST` único con las mismas acciones, campos, códigos de error y reglas de
  validación que `Logica.gs`. La lógica (vigencia de una cadena de correcciones, totales por turno y día,
  marca `revisar`, archivo a los 7 días) se porta a Python **con pruebas que comparan contra los mismos casos
  que ya cubren las pruebas de TypeScript/Apps Script**.
- Se le llama «API REST» en la conversación; en la práctica se conserva el punto único por acciones porque es
  lo que la app ya habla. Una API por recursos queda para cuando se sumen otras apps (propuesta).
- **Una diferencia deliberada con el contrato de hoy (propuesta):** un registro bien formado cuyo paciente el
  servidor todavía no tiene en su censo **se acepta con la marca `revisar`** en vez de rechazarse con
  `PACIENTE`. Motivo: con dos servidores, uno puede ir un minuto atrás del otro en el censo, y la app no
  reintenta lo rechazado; rechazar dejaría una anotación válida sin subir. La regla es la misma en todos los
  servidores para que lleguen al mismo estado.
- La app calcula la corrección vigente en el teléfono usando `recibidoEn` (`src/tens/core/vigentes.ts`). Por
  eso el servidor le envía en `recibidoEn` la hora de **primera recepción** (igual en todos los servidores) y
  lleva su cursor propio aparte, en `hasta`. Así no hay que tocar esa parte de la app.
- La app y los servidores están en dominios distintos (GitHub Pages ↔ servidor): la sesión viaja como hoy, en
  el cuerpo de la petición, sin cookies. El servidor responde con los permisos de origen cruzado solo para el
  origen de la app.

### 6.3 Qué cambia en la app (TypeScript)

1. La conexión guarda **una lista ordenada de direcciones** en vez de una. El enlace de configuración acepta
   varias; un enlace viejo con una sola sigue sirviendo.
2. Ante error de red, respuesta inválida o tiempo agotado, la app pasa a la siguiente dirección de la lista y
   sigue con su cola intacta. Vuelve a preferir la primera cuando responde de nuevo.
3. El cursor de bajada se guarda **por servidor**, porque `recibidoEn` es la hora de recepción de cada
   servidor. Bajar de nuevo algo ya visto no hace daño: los registros se reemplazan por identificador.
4. Nada más: pantallas, reglas clínicas y cola quedan como están.

### 6.4 Cómo se ponen al día los servidores

- **Registros:** cada servidor pide al otro, una vez por minuto, «lo que recibiste después de mi último
  cursor», con el mismo mecanismo de cursor que usa el teléfono, por un canal entre servidores con su propia
  llave. Como los registros son inmutables y su identificador es único, juntar lo de ambos es una unión sin
  conflictos. Cada servidor conserva la hora en que **él** recibió cada registro (para su cursor) y además la
  hora de la **primera recepción** en cualquier servidor, que es la que decide qué corrección está vigente,
  para que ambos lleguen al mismo resultado.
- **Si los dos reciben cosas distintas mientras no se ven:** no se pierde nada; al reconectarse se
  intercambian. Dos correcciones del mismo registro hechas en servidores distintos quedan ambas guardadas y
  gana la de primera recepción más reciente (la misma regla de hoy).
- **Dotación, PIN, códigos de activación, bloqueos, configuración:** se administran **solo en el principal**
  y bajan a los demás como copia de solo lectura. Excepción: los fallos de PIN y el bloqueo que ocurran en el
  segundo se envían al principal en el siguiente intercambio; mientras tanto el bloqueo rige en el servidor
  donde ocurrió.
- **Sesiones:** un token emitido por un servidor debe valer en el otro, para que el cambio no pida PIN de
  nuevo. Las sesiones (su huella, nunca el token) se intercambian igual que los registros. Si el teléfono
  cambia de servidor antes de que su sesión haya llegado, se le pide el PIN: es el único momento en que el
  cambio se nota, y dura a lo más un minuto de ventana.
- **Censo:** no se reparte entre servidores. Cada servidor en internet lo consulta por su cuenta al puente
  cada minuto, con la llave de solo lectura del puente (la misma que hoy usa el servicio de TENS). Así el
  censo sigue al día aunque el principal esté caído. Si el puente falla, cada servidor conserva su última
  copia y su hora, que la app ya muestra. La copia de la UCI recibe el censo desde el servidor del que se
  alimenta.
- **Censo de ensayo:** mientras no haya puente real, las camas ficticias se editan en la pantalla de
  coordinación del principal y bajan a los demás como el resto de la configuración (propuesta). Se conserva
  el interruptor de origen ENSAYO / PUENTE.
- **Copia de la UCI:** hace lo mismo que el segundo servidor pero solo saliendo a buscar; no recibe teléfonos.
  Si más adelante informática autoriza un túnel, se agrega su dirección a la lista de los teléfonos sin
  cambiar código.

### 6.5 Si el principal queda caído mucho tiempo

- Los teléfonos siguen en el segundo servidor sin intervención.
- Lo que queda detenido: altas de personas, códigos de activación, desbloqueos y cambios de configuración.
  El censo no se detiene (6.4).
- Para eso hay un guion manual de **«promover»**: convierte al segundo (o a la copia de la UCI, o a un
  servidor nuevo levantado con Docker) en principal. Es una decisión de una persona, no automática, para
  evitar que dos servidores se crean principales a la vez.

### 6.6 Seguridad

- Se conservan las tres capas de hoy (llave de unidad, correo + PIN, sesión) y el bloqueo a los 5 fallos.
- Se agregan: límite de intentos por tiempo y por origen; roles aplicados de verdad en el servidor
  (coordinación administra; TENS anota); auditoría como la actual. **No cambia** la regla de hoy de que
  cualquier persona con sesión puede corregir o anular un registro de otra (propuesta).
- **Pantalla de coordinación (propuesta):** vive solo en el principal, se entra con una cuenta propia de
  Django (correo, contraseña y segundo factor), distinta del PIN del teléfono, y se puede usar desde
  internet. La primera cuenta la crea Manuel desde el servidor.
- Huellas de PIN con el mecanismo de Django en vez de sha256 con sal; los PIN existentes de ensayo no se
  migran (se reactivan con código).
- Conexión cifrada en todos los servidores. Base de datos no expuesta a internet.
- Secretos (llaves, pimienta, llave entre servidores) en el `.env` de cada servidor, los carga Manuel.
- La llave del RCE de Diego sigue viviendo solo en el puente del censo. Ningún servidor nuevo la conoce.

### 6.7 Datos y respaldos

- Tablas equivalentes a las hojas de hoy: registros, archivo, censo, dotación, sesiones, configuración,
  auditoría; más el estado del intercambio (cursor por servidor par).
- Motor: PostgreSQL en el principal y en la UCI; en DirectAdmin, el que ofrezca la cuenta (MariaDB/MySQL es
  lo probable). El intercambio es a nivel de aplicación, así que no necesitan ser el mismo motor (propuesta).
- **Datos de ensayo de la planilla actual:** no se traspasan; el servidor nuevo parte de cero (propuesta).
- **Conservación (propuesta, sujeta a lo que exija el hospital, pregunta 4):** el servidor no borra registros
  ni auditoría. El «archivo» sigue siendo mover a otra tabla los registros de pacientes que salieron hace más
  de 7 días, ahora automático cada noche.
- Respaldo diario cifrado del principal, guardado fuera de él: 30 diarios y 12 mensuales (propuesta);
  restauración ensayada sobre una copia antes de dar el sistema por listo.

### 6.8 Operación

- Punto de salud en cada servidor, que además dice hace cuánto no logra intercambiar con su par.
- Aviso a Manuel si un servidor no responde o el intercambio lleva más de unos minutos atrasado.
- Guion de despliegue por servidor (respaldo, subir, instalar, migrar, reiniciar, comprobar), como en
  Kaironda. En DirectAdmin el intercambio de cada minuto corre con la tarea programada del panel.

## 7. Etapas

| Etapa | Qué se entrega | Cómo se sabe que está |
|---|---|---|
| 0 | Visto bueno de jefatura y respuesta del hospital sobre dónde pueden vivir los datos | Por escrito. Hasta entonces, solo censo de ensayo |
| 1 | Django con el contrato de TENS, en local con Docker | Las pruebas de paridad pasan; la app de TENS funciona contra él sin cambios |
| 2 | Principal publicado en DirectAdmin, pantalla de coordinación, respaldos y registro de sus caídas | Un teléfono real anota con censo de ensayo; restauración ensayada |
| 3 | Elección del segundo servidor con las caídas medidas; intercambio, y la app con lista de direcciones | Se apaga el principal a propósito: el teléfono sigue anotando y no se pierde ni duplica nada al volver |
| 4 | Copia viva en la UCI y guion de «promover» | La copia tiene lo mismo que el principal; se promueve en un ensayo |
| 5 | Puente del censo real (etapa C de TENS) y apertura al equipo | Con el visto bueno de la etapa 0 |
| Después | Diseño aparte para sumar Kaptus de kinesiología, con Diego | — |

Cada etapa va con su propio plan y su PR.

## 8. Lo que decide quien construye

- Estructura interna del proyecto Django y si se usa Django REST Framework o vistas simples.
- Servidor web y de aplicación dentro de Docker; cómo se emite el certificado.
- Forma exacta del canal entre servidores y de sus tablas de estado.
- Herramienta de avisos y de respaldo externo.
- Nombres de dominio (a acordar con Manuel al publicar).

## 9. Preguntas abiertas para Manuel

1. Resuelta el 8-dic-2026: se parte sin costo, con DirectAdmin de principal; el segundo servidor se elige
   en la etapa 3.
2. ¿Diego participa solo como informado en esta fase (TENS), o revisa?
3. ¿Quién dentro del hospital debe autorizar que los datos, aunque sin nombre ni RUT, vivan fuera de Google?
4. ¿Cuánto tiempo exige el hospital conservar estos registros? De eso dependen el tamaño de la base y los
   respaldos.
5. ¿Para qué se usará la copia de la UCI: solo como respaldo vivo, o alguien la va a consultar o imprimir
   desde ese computador, como con FileMaker? Lo segundo agrega pantallas y cuentas locales.
