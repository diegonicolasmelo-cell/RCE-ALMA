# PRD · Kaptus TENS — temperatura y pérdidas a pie de cama

**Estado:** Borrador para aprobación de Manuel. **No programado.**
**Dueño:** Manuel Fuentes.
**Fecha:** 7-dic-2026 (§9 Pertenencias: 8-dic-2026).
**Alcance:** una app nueva de celular para los TENS de la UPC Adulto («Kaptus TENS»), con su propio servicio y su
propia planilla, que lee los pacientes del Kaptus actual. Es la primera pieza de «Kaptus Systems»: una app por
estamento sobre los mismos pacientes.

**Queda FUERA:** el Kaptus de kinesiología (no se modifica su app ni sus datos); los ingresos de líquidos y el balance
neto; mostrar los datos de TENS en la sábana del RCE o en la estación del PC; el traspaso automático a ALMA; el nombre
y el RUT del paciente en el celular; los demás signos vitales; las apps de enfermería y de médicos.

**De dónde salen los datos de este documento:** el código de Kaptus se leyó en `RCE-ALMA` `00ca68a` (7-dic-2026) y el
del backend en `RCE-KINE` `cc8b6a3` (6-dic-2026). Nada se probó contra producción. Lo marcado «sin medir» o «sin
confirmar» es exactamente eso.

---

## 1. En dos líneas

**Hoy:** el TENS anota temperatura, diuresis y otras pérdidas en una hoja de papel, suma a mano al final del turno y
después copia todo a ALMA.

**Después:** lo anota una vez, en el celular, al lado de la cama. La app lleva sola la suma del turno, la de 24 horas y
la total desde el ingreso, y dibuja la curva de temperatura. A ALMA se copia un resumen ya sumado.

## 2. La historia

> La escena es armada con lo que Manuel contó en el chat (papel, suma a mano, traspaso a ALMA). El nombre y las cifras
> son ficticios. Falta reemplazarla por un caso real del turno: ver P08.

**ANTES.** Turno noche, 06:40. Paula, TENS, tiene seis pacientes. Lleva una hoja doblada en el bolsillo con una columna
por cama: cada vez que vacía una bolsa recolectora anota los mL, cada control de temperatura va en la cuadrícula. A las
07:30 se sienta a sumar con la calculadora del teléfono. En la cama 7 una cifra está escrita encima de otra y no sabe
si es 150 o 450. La entrega de turno la apura; pasa los totales a ALMA de memoria y a la carrera. El colega de día
parte de cero: no sabe cuánto lleva perdido el paciente desde que ingresó, salvo que hojee las hojas anteriores.

**DESPUÉS.** Turno noche, 02:10. Paula vacía la bolsa de la cama 7, abre Kaptus TENS, toca la cama y anota «Diuresis
350 mL». En la misma pantalla ve que el paciente lleva 900 mL en el turno, 2.150 mL en el día y 6.400 mL
desde el ingreso, y que la curva de temperatura viene subiendo desde las 22:00. A las 07:30 no suma nada: abre el
resumen de la cama, que trae los datos en el orden en que ALMA los pide, y los copia. Su colega de día abre la misma
cama y ve la misma historia.

## 3. Objetivos y no-objetivos

- **O1 · Registrar en el momento.** Un TENS anota una temperatura o una pérdida en pocos toques, con el celular en una
  mano, también sin señal.
- **O2 · Sumas automáticas.** Por cada paciente la app muestra las pérdidas del turno en curso, las de 24 horas (qué
  24 horas: R5 y P03) y las acumuladas desde el ingreso, separadas por tipo y en total.
- **O3 · Curva de temperatura.** Cada paciente tiene su cuadrícula de temperatura en el tiempo, como la de la hoja de
  papel.
- **O4 · Los mismos pacientes.** La lista de camas ocupadas es la del Kaptus actual. TENS no crea, no edita y no egresa
  pacientes.
- **O5 · Un total del que se puede fiar.** Cada suma dice hasta qué hora tiene datos y avisa si puede estar incompleta.
- **O6 · Traspaso a ALMA más corto.** Hay un resumen por paciente listo para copiar.
- **O7 · No estorbar a kinesiología.** Un problema en Kaptus TENS no enlentece ni rompe el Kaptus actual.
- **O8 · Dotación amplia.** Funciona con unas 24 personas inscritas (6 por turno, 4 turnos, según Manuel) y admite
  más sin cambios.

No-objetivos:

- **NO1.** No calcula balance hídrico neto: no registra ingresos (sueros, alimentación, medicamentos).
- **NO2.** No calcula diuresis por kilo y hora: no hay peso del paciente en el censo.
- **NO3.** No reemplaza a ALMA ni escribe en ella. El registro oficial sigue siendo ALMA.
- **NO4.** No muestra nombre ni RUT del paciente.
- **NO5.** No lleva alarmas ni avisos clínicos (fiebre, oliguria). Muestra datos; no interpreta.
- **NO6.** No permite registrar a un paciente que todavía no está en el Kaptus actual.
- **NO7.** No envía nada al RCE ni a la estación del PC en esta etapa.

## 4. Cómo funciona hoy → cómo va a funcionar

```text
HOY                                      DESPUÉS

TENS mide o vacía                        TENS mide o vacía
   │                                        │
   ▼                                        ▼
anota en la hoja de papel                anota en Kaptus TENS (celular)
   │                                        │  se guarda en el teléfono al instante
   ▼                                        ▼
suma a mano al final del turno           la app suma: turno, 24 h, desde el ingreso
   │                                        │  y sincroniza cuando hay señal
   ▼                                        ▼
copia cifras a ALMA                      copia el resumen ya sumado a ALMA
```

Cómo se conecta con lo que existe:

```text
  LO QUE YA EXISTE                          LO NUEVO

  Celular kinesiólogo (Kaptus)              Celular TENS (Kaptus TENS)
        │                                         │
        ▼                                         ▼
  Servicio del RCE KINE 3.0  ◄─ Puente del censo ◄─ Servicio de TENS
  (de Diego)                    (privado, limpia)   (de Manuel, llave de lectura)
        │                                         │
        ▼                                         ▼
  Planilla del RCE                          Planilla de TENS
```

Lo que se reutiliza del Kaptus actual, sin inventar piezas nuevas:

- **El modo sin conexión.** Cada registro se guarda primero en el teléfono y entra a una cola que se envía cuando hay
  señal, con reintentos. Enviar dos veces el mismo registro no lo duplica.
- **Nada se borra.** Los registros solo se agregan. Corregir es agregar un registro que reemplaza a otro.
- **La noción de turno** y la regla de que la madrugada pertenece a la noche del día anterior.
- **El enlace para conectar el celular,** que se abre una vez y deja la app configurada.
- **La forma de dibujar los gráficos** que ya usa Kaptus.
- **El repositorio y su publicación.** Kaptus TENS se construye desde el mismo repositorio que Kaptus y se instala como
  una app distinta, con su nombre e ícono.

Lo que es nuevo:

- **El servicio y la planilla de TENS,** en una cuenta de Manuel, separados de los del RCE.
- **El puente del censo.** Un servicio aparte, privado, lee del RCE qué camas están ocupadas y por quién, y guarda una
  copia sin nombre ni RUT. El servicio de TENS le pide esa copia con una llave de solo lectura y la refresca cerca de
  una vez por minuto. Los celulares de los TENS leen la copia de TENS; nunca hablan con el RCE ni con el puente, ni
  conocen sus llaves. Ver P01.
- **La dotación de TENS** y su ingreso con PIN.

Las pantallas, descritas (el diseño fino queda a quien construya):

1. **Camas.** La lista de camas ocupadas, con sexo y rango de edad, la última temperatura y las pérdidas del turno de
   cada una. Arriba, el turno en curso, quién está conectado y el estado de la sincronización.
2. **Paciente.** Los tres totales (turno, 24 h, desde el ingreso) con su hora de frescura, la curva de temperatura y la
   lista de lo anotado, lo más reciente primero. Dos botones grandes: «Temperatura» y «Pérdida».
3. **Anotar.** Un teclado numérico grande, la hora (por defecto la de ahora, corregible) y, en las pérdidas, el tipo.
4. **Resumen para ALMA.** Los datos del paciente para el turno y para las 24 horas, en el orden en que ALMA los pide.

## 5. Los datos

**Qué dispara cada cosa**

- Un TENS guarda una temperatura o una pérdida → nace un registro.
- Un TENS corrige o anula → nace un registro que apunta al que reemplaza.
- Pasa cerca de un minuto → el servicio de TENS refresca la copia del censo.
- Cierra el mes → los registros de pacientes egresados pasan al archivo.

**Paciente (copia del censo; el dueño es el RCE)**

- identificador del paciente: el mismo que le da el RCE al ingresar. Es estable aunque el paciente cambie de cama, y es
  nuevo en cada reingreso. ← es la llave con la que se guarda todo.
- cama actual.
- fecha y hora de ingreso ← desde aquí cuenta el acumulado «desde el ingreso».
- sexo.
- rango de edad ← el RCE entrega la edad exacta; el servicio de TENS la convierte a rango y no guarda la exacta.
- estado: ocupando cama, o ya no aparece en el censo.
- visto por última vez en el censo: fecha y hora ← permite avisar que la lista puede estar vieja.

**Registro de TENS (solo se agregan)**

- identificador propio del registro, creado en el celular ← evita duplicados al reenviar.
- identificador del paciente, y la cama en que estaba al anotar (solo como referencia).
- tipo: temperatura o pérdida.
- hora del control: cuándo ocurrió, según quien anota ← decide a qué turno y a qué día pertenece.
- para temperatura: valor en grados Celsius con un decimal.
- para pérdida: clase (diuresis, vómito, deposición, drenaje, sonda nasogástrica, otra); si fue medida, el volumen en
  mL; si no fue medida, cantidad o aspecto en palabras cortas.
- observación breve, opcional y sin datos que identifiquen al paciente.
- autor: quién tenía la sesión abierta.
- hora de recepción en el servidor ← sirve para que los demás celulares reciban lo que se subió tarde.
- reemplaza a: el registro que corrige, si corrige alguno.
- anulado: sí o no, con el motivo.

**Persona de la dotación**

- identificador de ingreso, nombre visible, turno (los cuatro turnos), rol (TENS o coordinación), estado
  (activa o desactivada).
- huella del PIN, nunca el PIN.
- intentos fallidos y bloqueo.
- código de activación de un solo uso para el primer PIN.

**Sesión de turno**

- a quién pertenece, cuándo se abrió, cuándo vence (cerca de 12 horas), desde qué equipo.

**Configuración**

- hora de inicio del turno día y del turno noche ← ver P02.
- interruptor general de escritura ← permite dejar la app en solo lectura ante un problema.
- minutos entre refrescos del censo.

**Auditoría**

- quién ingresó, quién corrigió o anuló y cuándo. Sin datos clínicos repetidos.

**Candados**

- Un mismo registro no entra dos veces aunque el celular lo reenvíe.
- Un registro corregido o anulado no suma.
- Una pérdida no medida nunca suma.
- Sin sesión vigente no se escribe ni se lee.

## 6. Reglas, promesas y pendientes

**Reglas**

- **R1.** Solo se puede anotar sobre un paciente que aparece ocupando cama en la copia del censo.
- **R2.** Todo registro pertenece al paciente, no a la cama. Si lo trasladan, sus registros lo siguen. Si egresa y entra
  otro a esa cama, el nuevo parte en cero.
- **R3.** El turno de un registro lo decide la hora del control, no la hora en que se subió.
- **R4.** «Pérdidas del turno» suma los mL de los registros cuya hora del control cae en el turno en curso.
- **R5.** «Pérdidas de 24 horas» suma los mL del día de balance en curso: el turno día y la noche que le sigue. Ver P03.
- **R6.** «Desde el ingreso» suma todos los mL del paciente desde su fecha de ingreso según el censo.
- **R7.** Cada total se muestra en conjunto y desglosado por clase de pérdida. Las pérdidas no medidas se muestran
  contadas aparte («2 deposiciones sin medir») y la pantalla dice que no están en la suma.
- **R8.** Cada total lleva la hora hasta la que tiene datos sincronizados. Si el teléfono tiene registros propios sin
  subir, o lleva más de unos minutos sin recibir novedades, el total se marca como posiblemente incompleto.
- **R9.** El servidor también calcula los totales. Cuando el teléfono no tiene nada propio por subir y su total difiere
  del servidor, se muestra el del servidor. Mientras tenga registros sin subir, muestra su propio total, que los
  incluye, marcado como posiblemente incompleto según R8.
- **R10.** La hora del control no puede ser futura ni anterior en más de 24 horas. Si cae antes del turno en curso, la
  app pide confirmar y el registro cuenta para el turno al que pertenece esa hora, no para el actual.
- **R11.** Una temperatura fuera de un rango creíble, o un volumen desmedido, pide confirmación antes de guardarse. Los
  límites exactos son de P04.
- **R12.** Corregir o anular deja a la vista quién lo hizo y cuándo; el registro original no desaparece del historial.
  Siempre se corrige el registro vigente. Si dos personas corrigen el mismo registro, vale la corrección que el
  servidor recibió al último y la otra queda en el historial. Un registro anulado no se puede corregir.
- **R13.** Cualquier TENS con sesión puede anotar en cualquier cama ocupada. No hay asignación de camas por persona.
- **R14.** Para entrar se necesita el PIN propio. Cinco PIN errados seguidos bloquean a esa persona hasta que
  coordinación la desbloquee.
- **R15.** El primer PIN se define con un código de activación de un solo uso que entrega coordinación.
- **R16.** La sesión dura cerca de un turno. Vencida, la app pide el PIN de nuevo; lo anotado sin sesión no se pierde y
  se sube al volver a entrar.
- **R17.** El autor de un registro es siempre el dueño de la sesión; no se puede firmar por otro. En un teléfono
  compartido cada persona entra con su PIN, y la pantalla muestra siempre quién está conectado y cómo cambiar de
  persona.
- **R18.** Si el servicio del RCE no responde, Kaptus TENS sigue con la última copia del censo y avisa desde qué hora
  es. Se puede seguir anotando en los pacientes de esa copia.
- **R19.** Los registros de un paciente que ya no aparece en el censo quedan de solo lectura y se pueden consultar
  durante siete días; en el cierre de mes siguiente pasan al archivo. Los registros de un paciente que sigue
  hospitalizado nunca se archivan, así que «desde el ingreso» no pierde nada al cambiar de mes.
- **R20.** La curva de temperatura muestra por defecto las últimas 24 horas y permite ver hacia atrás hasta el ingreso.
- **R21.** Coordinación da de alta, desactiva y desbloquea personas. Desactivar o bloquear cierra la sesión abierta de
  esa persona y no borra lo que anotó.
- **R22.** Lo que anota un TENS llega a los demás teléfonos en su siguiente sincronización. La meta es menos de un
  minuto con señal; el tiempo real está sin medir.
- **R23.** Si el teléfono tenía guardado un registro de un paciente que egresó antes de que se subiera, el servidor lo
  acepta igual. Si la hora del control es posterior al momento en que el paciente dejó de aparecer en el censo, el
  registro queda marcado para que coordinación lo revise.
- **R24.** Antes de guardar una pérdida, si otra persona anotó una de la misma clase en ese paciente hace poco, la app
  la muestra y pregunta si es otra. Es la defensa contra la doble anotación en la entrega de turno.
- **R25.** Si el reloj del teléfono difiere en más de unos minutos del reloj del servidor, la app lo avisa y no deja
  anotar hasta corregirlo.
- **R26.** Un reingreso es un paciente nuevo: parte en cero y no muestra la estadía anterior. Sin RUT no hay cómo
  unirlas.

**Promesas**

- Un registro guardado en el teléfono no se pierde por falta de señal.
- Ningún registro se cuenta dos veces.
- Nada se borra: se corrige o se anula, con autor.
- El celular de un TENS nunca recibe nombre ni RUT de un paciente.
- La llave del servicio del RCE nunca llega a un celular de TENS ni al servicio de TENS: vive, si se usa, solo en el
  puente.
- Kaptus TENS no escribe nada en el RCE ni en el Kaptus de kinesiología.
- Ningún total se muestra sin su hora de frescura.
- Si Kaptus TENS se cae, el Kaptus de kinesiología sigue igual.

**Pendientes**

- **P01 · Manuel · Montar el puente del censo.** *Resuelto en diseño el 7-dic-2026, sin pedirle cambios a Diego.* El
  censo pasa por tres capas. La primera es Kaptus y el RCE, como hoy, con su llave. La segunda es un puente: un
  servicio aparte, al que solo entra la cuenta de Manuel, que lee el censo del RCE, descarta nombre, RUT y edad exacta
  y guarda una copia limpia. La tercera son las apps de Kaptus Systems, que le piden esa copia al puente con una llave
  que solo sirve para leerla. El puente lee el RCE de una de dos formas, a elegir al montarlo: abriendo la planilla
  del RCE con la cuenta de Manuel (no guarda ninguna llave de Kaptus) o con la llave de la app que ya existe (queda
  guardada solo en el puente; esa llave también puede escribir en Kaptus, y cada consulta deja una fila en la
  auditoría del RCE: unas 720 al día). El puente no tiene ninguna acción de escritura.
  *Mientras no esté montado:* Kaptus TENS sigue con el censo de ensayo. *Sin verificar:* que la cuenta de Manuel pueda
  abrir la planilla del RCE; que el enlace entre Kaptus y el RCE esté encendido en producción; que la hoja de camas
  en producción use los nombres leídos en el código (`RCE-KINE` `cc8b6a3`, `v2/esquema.gs`). Conviene avisarle a
  Diego que hay otro sistema leyendo esa hoja.
- **P02 · Manuel · Horas de turno de los TENS.** El Kaptus de celular usa 08:00 y 20:00 (`src/core/turnos.ts`, anotado
  como «supuesto a confirmar») y el RCE usa 09:00 y 21:00 (`v2/esquema.gs`, configurable). *Mientras no se decida:* 08:00 y 20:00, configurable sin tocar
  la app.
- **P03 · Manuel · Qué son «24 horas».** Día de balance (del inicio del turno día al inicio del siguiente) o las
  últimas 24 horas corridas desde ahora. *Mientras no se decida:* día de balance (supuesto mío; no sé cómo se cierra hoy en papel).
- **P04 · Manuel, con la jefatura de TENS · Catálogo y límites.** Lista definitiva de clases de pérdida, si la
  temperatura lleva sitio de medición, y los rangos que piden confirmación. *Mientras no se decida:* las seis clases
  de §5, temperatura sin sitio, confirmación bajo 34 °C, sobre 41 °C y sobre 2.000 mL por registro, y aviso de
  posible doble anotación (R24) dentro de 30 minutos.
- **P05 · Manuel · Con qué se identifica un TENS al entrar.** Correo (como en Kaptus) u otro identificador, sabiendo
  que no todos usan correo institucional. No se usará el RUT. *Mientras no se decida:* correo.
- **P06 · Manuel · Autorización.** Visto bueno de la jefatura para guardar temperatura y pérdidas, sin nombre ni RUT,
  en una planilla de una cuenta de Google de Manuel. *Mientras no exista:* no se cargan datos de pacientes reales.
- **P07 · Manuel · Orden del resumen para ALMA.** Hace falta ver la pantalla de ALMA donde se digitan estos datos.
  *Mientras no exista:* el resumen sale por clase de pérdida y luego temperatura, por hora.
- **P08 · Manuel · La historia real.** Reemplazar la escena de §2 por un caso del turno, con su momento y su dolor.
- **P09 · Manuel · Piloto.** Qué turno parte, cuántos días corre en paralelo con el papel y qué diferencia entre los
  totales de la app y los del papel se acepta para dejar el papel. *Propuesta:* un turno, dos semanas.
- **P10 · Manuel y Diego · Publicación de la app.** La app de celular se publica desde el repositorio de Diego, así que
  cada versión de Kaptus TENS pasa por su `main`. Si Manuel prefiere publicar sin esa dependencia, Kaptus TENS se
  publica desde un sitio propio y el código compartido se copia. *Mientras no se decida:* mismo repositorio.

## 7. Riesgos que este diseño acepta

- **Retraso del censo.** Un ingreso hecho en el Kaptus actual aparece en Kaptus TENS tras el refresco del puente y el
  de TENS. La meta es menos de tres minutos; el tiempo real de la consulta al RCE está sin medir.
- **Techo de la planilla.** Se estiman entre 500 y 1.000 registros al día: 18 camas con uno o dos registros por cama
  y hora (supuesto, sin medir). El archivo mensual mantiene
  chica la hoja viva. Si Kaptus Systems suma más estamentos, habrá que cambiar de almacenamiento; por eso la app no
  debe depender de que detrás haya una planilla.
- **Carga en el cambio de turno.** Un ensayo del 7-dic-2026 con datos ficticios («un servicio por estamento», 22
  personas simuladas) dio casi cero rechazos en uso normal, 29 % de rechazos con las 22 escribiendo a la vez y, tras
  unos 35 minutos de uso sostenido, demoras de 20 a 60 segundos en uno de cada veinte pedidos, de causa sin aclarar.
  (Tomado del registro de hechos de Manuel; no se repitió para este documento.) Por eso la app nunca espera al
  servidor para guardar ni para sumar.
- **Dependencia del formato del censo.** Si el RCE cambia lo que entrega, Kaptus TENS debe notarlo y avisar, no
  mostrar camas equivocadas.
- **El traspaso a ALMA sigue siendo a mano.** Se acorta, no desaparece.
- **Un solo mantenedor.**

## 8. Cómo se sabrá que está listo

- Dos teléfonos anotan en la misma cama y los dos muestran el mismo total después de sincronizar.
- Un teléfono sin señal anota, recupera la señal y el registro aparece en el otro sin duplicarse.
- Un registro de las 07:50 y otro de las 08:10 caen en turnos distintos, y el de las 03:00 cae en la noche del día
  anterior.
- Una corrección cambia el total; una anulación lo descuenta; el historial muestra ambas con su autor.
- Una deposición sin medir aparece contada y no altera los mL.
- Un paciente trasladado de cama conserva sus totales y su curva; el que ocupa su cama anterior parte en cero.
- Con el servicio del RCE apagado, la app avisa la hora de la última copia del censo y deja seguir anotando.
- En lo que llega al teléfono no hay ningún nombre ni RUT.
- Cinco PIN errados bloquean a la persona.
- El Kaptus de kinesiología pasa sus pruebas sin cambios.

## 9. Pertenencias

**Pedido de Manuel (8-dic-2026):** «un menú de pertenencias, que sea un block de notas que no se modifica hasta la
salida del paciente, con opción de imprimir y revisión». Las decisiones marcadas *(Manuel, 8-dic-2026)* son
respuestas suyas; las marcadas *(propuesta)* las tomó quien programó y quedan para su visto bueno.

**Cómo funciona.** En la ficha del paciente hay una fila «Pertenencias» con su estado (cuántas cosas, falta la
entrega, lista cerrada). Adentro: un bloc de notas grande (una cosa por línea), «Guardar», el historial de versiones y
la entrega al egreso. En el PC, además, «Imprimir».

**Reglas**

- **R27 · Una lista por estadía.** La lista pertenece al paciente (su identificador del censo), no a la cama: lo
  sigue si lo trasladan y un reingreso parte con una lista nueva (R2, R26).
- **R28 · Editable con registro** *(Manuel, 8-dic-2026)*. Cada «Guardar» agrega una versión con el texto completo,
  su autor y su hora. Ninguna versión se borra ni se sobrescribe; el historial las muestra todas.
- **R29 · Autor = nombre de DOTACION** *(propuesta)*. El servicio pone como autor el nombre de la persona en DOTACION
  (si está vacío, su correo). El correo queda solo en la planilla; no viaja a los teléfonos.
- **R30 · Se escribe mientras el paciente está.** Solo se agregan versiones mientras el paciente ocupa cama. Una
  versión escrita sin señal antes de su salida y subida después se acepta (como R23); una escrita después de la
  salida se rechaza.
- **R31 · Dos personas editando: manda el servidor.** Cada versión dice sobre cuál se escribió. Si en el servidor ya
  hay una más nueva (otra persona guardó antes), la versión se rechaza; el teléfono la muestra en «No se guardaron»
  con su texto y ofrece «Usar mi texto» (para rehacerla sobre la vigente) o «Descartar». Lo mismo vale para una
  entrega hecha sobre una lista que cambió.
- **R32 · Entrega al egreso = revisión** *(Manuel, 8-dic-2026)*. Se revisa ítem por ítem qué se entrega y a quién,
  anotando solo parentesco o rol («hija», «servicio de destino»); quien recibe por defecto vale para todos los ítems
  y se puede cambiar por ítem. Un ítem puede quedar «no se entrega». La entrega cierra la lista: después no se edita
  ni se vuelve a entregar.
- **R33 · Cuándo se puede entregar** *(propuesta, sobre la sugerencia de Manuel)*. Siempre que el paciente ya salió
  del censo y sigue visible (los 7 días de R19). Mientras sigue en el censo, solo marcando «sale hoy (traslado o alta
  inminente)», que queda anotado en la entrega como anticipada. Razón: las pertenencias suelen irse con el paciente
  antes de que el RCE registre el egreso (el censo se actualiza después), y exigir la salida del censo obligaría a
  entregar de memoria. El riesgo de cerrar la lista de alguien que al final no sale queda a la vista: la entrega
  dice «anticipada» y coordinación lo ve en la planilla.
- **R34 · Sin nombres ni RUT.** La casilla lo dice. Un texto (lista, quien recibe o a quién) con forma de RUT chileno
  (12.345.678-5, 12345678-5, 12345678K) no se puede guardar: la app avisa y el servicio lo rechaza igual. Los nombres
  no se pueden detectar; queda en la instrucción.
- **R35 · Imprimir solo en el PC** *(Manuel, 8-dic-2026)*. «Imprimir» aparece desde 768 px de ancho (la misma regla
  que oculta la curva en el teléfono). La hoja trae cama, fecha de ingreso, la lista vigente con su versión y autor,
  el estado de la entrega con el detalle por ítem, el historial de versiones y espacio para las firmas de quien
  entrega y quien recibe. El nombre del paciente tiene una línea para escribirlo a mano en el papel: no pasa por la
  app *(propuesta)*.
- **Límites** *(propuesta)*: 2.000 caracteres y 60 líneas por lista; 40 caracteres para quien recibe.

**Datos: hoja PERTENENCIAS (solo se agregan filas)**

- identificador de la fila (creado en el teléfono; reenviarla no la duplica), identificador del paciente, cama al
  guardar.
- versión (1, 2, 3… la fija el servidor), tipo (VERSION o ENTREGA), texto (la lista completa; en la entrega, la que
  se revisó).
- entrega: por ítem, si se entrega y a quién; quién recibe; si fue anticipada; cerrada.
- previa: la fila sobre la que se escribió (R31).
- autor (nombre), correo (solo planilla), hora del teléfono al escribir, hora de recepción del servidor.
- La auditoría anota cada versión y cada entrega (quién, paciente y número de versión, sin el texto).

Sin señal funciona como las anotaciones: se guarda primero en el teléfono y sube en la siguiente sincronización. Las
filas de los pacientes visibles bajan a todos los teléfonos.

**Montaje en una planilla que ya tiene datos.** Basta pegar Logica.gs y Codigo.gs nuevos y correr «Preparar hojas»:
crea solo la hoja que falta (PERTENENCIAS) y no toca las demás.

**Queda FUERA:** reabrir una lista cerrada (si se cerró por error, hoy lo corrige coordinación en la planilla);
fotos de las pertenencias; archivar las listas (la hoja crece poco y queda en la planilla; los teléfonos dejan de
verlas a los 7 días del egreso, R19); el servidor Django de `servidor/` (aún no conoce pertenencias: un teléfono que
las mande a ese servidor no recibe respuesta de pertenencias y las deja por subir).

**Cómo se sabrá que está listo** (e2e `e2e/tens.cjs`, puntos P-…): se crea la lista y llega con el nombre del autor;
editar deja dos versiones en el historial; una versión hecha sin señal sobre una lista vieja se rechaza y se puede
recuperar; un RUT no se guarda ni lo acepta el servicio; la entrega de un egresado registra ítem por ítem y cierra la
lista; una lista cerrada no se edita; en PC se imprime con firmas y en el teléfono no aparece «Imprimir»; §8.8 sigue
sin nombres ni RUT.
