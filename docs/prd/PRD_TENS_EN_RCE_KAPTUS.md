# PRD · El TENS dentro de RCE Kaptus: pacientes reales, sus controles y la temperatura en el RCE

**Estado:** Aprobado por Manuel el 21-dic-2026. **No programado.** Los pendientes P01–P11 siguen abiertos donde se indica.
**Dueño:** Manuel Fuentes. La parte del RCE del PC (§4.5 y R12) se acuerda con Diego Melo.
**Creado:** 21-dic-2026, el día del corte a Django. La base es `develop` del fork en `1dd2e42` y producción en `3c7e0d6`.
**Reemplaza en parte a:** `docs/prd/PRD_KAPTUS_TENS.md` (7-dic). De ese documento siguen vigentes las sumas, la
corrección y anulación de registros, el aviso de doble anotación, el trabajo sin señal y Pertenencias. Lo que cambia está en «Qué cambió respecto
del PRD del 7-dic», al final.

**Alcance:** el TENS entra a Kaptus con la misma cuenta y la misma entrada que un kinesiólogo. Ve los pacientes reales
de la unidad con su nombre y registra sus controles: temperatura, diuresis, otras pérdidas y pertenencias. La base
guarda cada control para un balance hídrico futuro, y el RCE del PC muestra la temperatura de cada paciente con su
gráfico.

**NO toca:** las evoluciones ni ningún registro de kinesiología · el cifrado ni la contraseña de la unidad en el PC ·
el cálculo del balance hídrico (se define con los usuarios de enfermería) · la digitación en ALMA, que sigue haciendo
el TENS · Google, que quedó en solo lectura desde el corte.

---

## 1 · Resumen

**Hoy:** el TENS anota en un papel propio cualquiera y después digita en ALMA. La app de TENS que existe usa otra
cuenta y otra entrada, y muestra tres camas de ensayo sin nombre.

**Después:** el TENS entra a Kaptus como cualquiera del equipo, toca a su paciente por nombre y anota el control al
lado de la cama. Al momento de pasar a ALMA tiene el resumen en el mismo orden que la pantalla de ALMA.

## 2 · La historia

**ANTES.** Turno noche en la UPC. A las 02:00 la TENS de las camas 3 a 6 vacía la bolsa de orina de la cama 4,
mide 350 mL y lo anota en una hoja doblada que lleva en el bolsillo, junto a las temperaturas de las 00:00. A las 07:30,
antes de entregar el turno, se sienta frente a ALMA con la hoja arrugada. Suma a mano la diuresis de cada paciente,
busca qué pasó con el vómito de la cama 6 y digita todo. Si la hoja se perdió o una cifra no se lee, el dato no existe.

**DESPUÉS.** Mismo turno. A las 02:00 saca el celular, abre Kaptus, toca «Cama 4 · nombre del paciente» y anota
«Diuresis 350 mL». La cama 6 vomita: elige «Otra pérdida», escribe «vómito» y pone 150 mL. A las 07:30 abre cada
paciente y lee el resumen: temperatura, diuresis del turno, otras pérdidas y lo que cambió en pertenencias. Lo pasa a
ALMA en ese mismo orden. Esa noche no usó ningún papel. La base guardó cada control con su hora, para que enfermería
pueda calcular el balance cuando lo pida.

> La escena es un modelo armado con lo que contó Manuel el 21-dic-2026 (los TENS ya no usan la hoja oficial: anotan
> en un papel propio y van directo a ALMA). Ver P01.

## 3 · Objetivos / No-objetivos

- **O1 · Una sola entrada.** El TENS entra con su correo y su PIN, por la misma puerta que un kinesiólogo, y su rol
  decide qué funciones ve. Ni otra cuenta ni otra llave.
- **O2 · Pacientes reales con nombre.** El TENS ve las camas ocupadas de la unidad (hoy, la UPC) con el nombre del paciente, igual
  que el Kaptus de los kinesiólogos, y lo reconoce sin dudar a qué cama corresponde.
- **O3 · Registro del control.** Temperatura, diuresis, otras pérdidas con nombre libre en mL, y pertenencias.
- **O4 · Resumen para ALMA.** Por paciente y por turno, en el orden temperatura → diuresis → otras pérdidas →
  pertenencias.
- **O5 · Nada se pierde.** Cada control queda en la base con el paciente, la hora, la cantidad y quién lo anotó, sin
  borrarse nunca, para que mañana se calcule cualquier balance (12 h, 24 h, desde el ingreso).
- **O6 · Temperatura en el RCE.** En el PC, la ficha de cada paciente muestra todas sus temperaturas y un gráfico en el
  tiempo.

- **NO1** No calcula el balance hídrico, ni ingresos ni egresos de enfermería. Solo guarda los datos para hacerlo.
- **NO2** No escribe en ALMA ni se conecta con ALMA.
- **NO3** No le deja al TENS escribir evoluciones, eventos ni ningún registro de kinesiología.
- **NO4** No crea usuarios de enfermería ni de otras unidades.
- **NO5** No guarda el nombre ni el RUT del paciente en la base de TENS ni en el disco del teléfono (solo en la
  memoria de la app mientras está abierta, como Kaptus).

## 4 · Cómo funciona hoy → cómo va a funcionar

### 4.1 La entrada

```
HOY                                         DESPUÉS
Kinesiólogo → /app/ → correo + PIN          Kinesiólogo → /app/ → correo + PIN        (igual)
   (dotación MOVIL_USUARIOS + Credencial)
TENS → /app/tens/ → llave de app            TENS → /app/ → correo + PIN               (igual que el kine)
   + código de activación + PIN propio         su fila en la dotación dice rol TENS
   (tens.Persona, otra base, otro bloqueo)     → ve las funciones de TENS
```

Se reutiliza lo que ya usa el kinesiólogo: la dotación, el PIN con pimienta, el bloqueo tras 5 fallos, el PIN
temporal de Coordinación, la huella y la sesión que vence en el corte de turno. La entrada propia de TENS (llave
global, código de activación, `tens.Persona`) deja de usarse. Ver P02 para su retiro y P04 para si el TENS
entra por la misma dirección `/app/` (recomendado) o por otra, siempre con esta misma cuenta.

### 4.2 Los pacientes

```
HOY                                         DESPUÉS
CensoEnsayo (3 camas inventadas)            CAMAS_ESTADO del RCE (base rce), el mismo censo
   → copia sin nombre en tens.Paciente         que ya lee el Kaptus de los kinesiólogos
                                            → lista con cama y nombre, como Kaptus
```

El nombre llega igual que al kinesiólogo: por la lectura del censo del RCE, con el mismo interruptor
(`KAPTUS_NOMBRES_CELULAR`) y queda solo en la memoria de la app abierta. Lo nuevo: la línea de la bitácora de esa
 lectura dice qué persona la hizo (hoy queda a nombre de un usuario genérico, «pulse»). La base de TENS
sigue guardando solo el identificador del paciente (`PATIENT_ID`), la cama, el ingreso, el sexo y el rango de edad.

### 4.3 El registro del control

```
HOY                                         DESPUÉS
Temperatura                                 Temperatura
Pérdida: diuresis, vómito, deposición,      Diuresis (siempre a la vista)
   drenaje, SNG, otra                       Otra pérdida: el TENS escribe qué es (vómito,
                                               diarrea, drenaje…) y la cantidad en mL
Pertenencias                                Pertenencias (igual: queda lo constante y se
                                               registra cuando cambia)
```

### 4.4 El resumen para ALMA

Por paciente, en el turno en curso y en el anterior, en este orden:

1. Temperatura: cada control con su hora, la máxima y la mínima.
2. Diuresis: el total del turno y cada medición.
3. Otras pérdidas: cada una con el nombre que escribió el TENS, su total del turno y cada medición.
4. Pertenencias: lo vigente, con lo que cambió durante el turno destacado.

### 4.5 La temperatura en el RCE del PC

```
HOY                                         DESPUÉS
La temperatura vive solo en el celular      La ficha del paciente en /rce/ muestra todas sus
   del TENS (curva por paciente)               temperaturas desde el ingreso: tabla con hora y
                                               autor, y un gráfico en el tiempo
```

Lee los mismos controles de la base de TENS por `PATIENT_ID`. Solo lectura: en el PC no se anotan ni se corrigen
temperaturas (ver P05).

## 5 · Los datos

**Disparador:** el TENS guarda un control en el celular; si no hay señal, sube cuando vuelve, como hoy.

**Por persona del equipo** (dotación `MOVIL_USUARIOS`, base `rce`):
- `rol`: se agrega el valor `TENS` a los que ya existen. ← decide qué funciones ve en Kaptus y qué acciones acepta el
  servidor.

**Por control** (`tens.Registro`, base `default`; ya existe y ya guarda paciente, cama, tipo, hora, temperatura, clase,
mL, autor, correcciones y anulaciones):
- `clase`: pasa a dos valores para lo nuevo, `DIURESIS` y `OTRA`. Los valores viejos (vómito, deposición, drenaje,
  SNG) se siguen leyendo si existen.
- `detalle` (nuevo, texto corto): el nombre que el TENS le da a una «otra pérdida». ← obligatorio cuando la clase es
  `OTRA`, para que el balance de mañana distinga un vómito de un drenaje.
- `autor`: el correo de la cuenta de Kaptus del TENS.
- Candado anti-duplicado: el identificador que el teléfono le pone a cada control (ya existe). Un control que sube dos
  veces queda una sola vez.

**Por paciente** (`tens.Paciente`): se llena desde `CAMAS_ESTADO` y no desde `CensoEnsayo`. Sin nombre, sin RUT, sin
edad exacta ni diagnóstico.

**Lo que no se borra:** un control corregido o anulado queda en la base con su motivo. Un paciente dado de alta se
archiva con una marca, sin borrar sus controles (así funciona ya `tens_archivar`).

## 6 · Reglas, promesas y pendientes — el acuerdo

**Reglas**

- **R1** Una persona del equipo con rol TENS entra a Kaptus con su correo y su PIN, igual que un kinesiólogo. Si
  falla 5 veces queda bloqueada con la misma regla.
- **R2** El TENS ve en Kaptus solo sus funciones: la lista de pacientes, los controles y las pertenencias. No ve ni
  escribe evoluciones, eventos ni registros de kinesiología.
- **R3** El servidor rechaza cualquier acción de kinesiología que llegue de una sesión con rol TENS, aunque el teléfono
  la mande. Lo que manda es el rol de la sesión, no la pantalla.
- **R4** El TENS ve todas las camas ocupadas de la unidad (hoy solo existe la UPC), con el nombre del paciente cuando el interruptor de nombres
  está encendido; si está apagado, ve «Sin nombre · cama N», como el kinesiólogo.
- **R5** El servidor decide a qué paciente va un control, con su propio censo, nunca solo con lo que diga el teléfono.
  Si el paciente sigue en la unidad, el control queda con él aunque lo hayan trasladado de cama (con la cama donde se
  anotó). Si ya no está en la unidad, o la cama tenía otro paciente, el control queda marcado para revisar y no se
  suma a nadie hasta que alguien lo resuelva (P09).
- **R6** La diuresis siempre está a la vista en la pantalla del paciente. Una «otra pérdida» no se guarda sin nombre y
  sin cantidad en mL.
- **R7** Una temperatura fuera de un rango creíble, o una cantidad desmedida, pide confirmación antes de guardarse,
  como en el PRD del 7-dic. Los límites exactos siguen pendientes (P10).
- **R8** Los turnos duran 12 horas y cortan a las 08:00 y a las 20:00 para todo el sistema: TENS, kinesiólogos y el
  RCE del PC (Manuel, 21-dic-2026). El día de balance va de 08:00 a 08:00. El RCE del PC trae hoy 09:00 y 21:00 por
  defecto: hay que dejarlo en 08:00 y 20:00 antes de mostrar la temperatura en el PC (ver P11).
- **R9** El resumen para ALMA sigue el orden temperatura → diuresis → otras pérdidas → pertenencias.
- **R10** Pertenencias muestra lo vigente y registra cada cambio con su hora y autor.
- **R11** El nombre del paciente nunca se guarda en la base de TENS ni en el disco del teléfono. Cada lectura del
  censo con nombres queda en la bitácora con la persona que la hizo.
- **R12** En el RCE del PC, cualquier persona que pueda abrir la ficha del paciente ve sus temperaturas y su gráfico,
  solo para leer. Los controles anulados no se dibujan; los corregidos se ven con su último valor.
- **R13** Una persona tiene un solo rol en la dotación. Si alguien fuera TENS y kinesiólogo a la vez, se resuelve en
  P03, no con dos filas.
- **R14** Un control a medio escribir cuando vence la sesión en el corte de turno no se pierde: queda en el teléfono
  y sube cuando la persona vuelve a entrar, con su hora original.

**Promesas**

- Un control llega una sola vez a la base, aunque el teléfono lo mande dos veces.
- Ningún control se borra: se corrige o se anula, con motivo, y queda el historial.
- El TENS no puede cambiar nada de kinesiología, ni por pantalla ni por llamada directa al servidor.
- Si el censo no se puede leer, el TENS sigue viendo la última lista mientras la app esté abierta, con un aviso de
  que puede estar atrasada. Si cierra la app sin señal, ve las camas sin nombre hasta que vuelva la señal.

**Pendientes**

- **P01 · Manuel · La historia real.** Reemplazar la escena de §2 por un turno real de un TENS.
- **P02 · Manuel · Retiro de la entrada propia de TENS.** Qué pasa con `/app/tens/`, la llave global y las cuentas de
  `tens.Persona`. Recomendación: quitarlos cuando el TENS ya entre por `/app/`, porque hoy no hay TENS reales usándolos
  (no verificado en producción). Mientras no se decida, siguen ahí pero sin pacientes reales.
- **P03 · Manuel · Quiénes son los TENS.** La lista de TENS para agregar a la dotación con rol TENS, y quién les entrega
  el primer PIN (Coordinación, como al resto).
- **P04 · Manuel · Una sola app o dos pantallas.** Recomendación: la misma app `/app/` y, según el rol, el TENS ve sus
  funciones. Si Manuel prefiere mantener una dirección aparte para el TENS, la entrada igual es la de R1.
- **P05 · Manuel y Diego · La temperatura en el RCE del PC.** Dónde va en la ficha del paciente y cómo se ve. La
  pantalla del PC es la de Diego. Hasta que se acuerde, O6 no se programa y el resto sí.
- **P06 · Manuel, con enfermería · El balance hídrico.** Qué ventanas (12 h, 24 h, desde el ingreso), qué ingresos y
  quién lo ve. Se define al crear los usuarios de enfermería. Este PRD solo garantiza que los datos estén.
- **P07 · Manuel · Otras pérdidas frecuentes.** Si conviene ofrecer como atajo los nombres que más se escriben
  (vómito, diarrea, drenaje) sin cerrar la lista. Mientras tanto, se escriben a mano.
- **P08 · Manuel · Piloto.** Qué turno parte y cómo se comprueba que el resumen coincide con lo que se digitó en ALMA.
- **P09 · Manuel · Quién resuelve los controles «para revisar».** Recomendación: Coordinación los ve en una lista y
  los asigna o los anula con motivo. Mientras no se decida, quedan guardados sin sumar.
- **P10 · Manuel · Límites de temperatura y cantidad.** El PRD del 7-dic propuso 34–41 °C y 2.000 mL por registro
  mientras no se decida.
- **P11 · Manuel · Cambiar la hora de turno en el RCE del PC.** *Decidido el 21-dic-2026: 08:00 y 20:00 para todos.*
  Falta leer qué valor tiene hoy producción, y cambiarlo con OK de Manuel. Es un cambio de datos de producción, así que
  va con respaldo. Hay que avisar al equipo, porque mueve qué evoluciones caen en cada turno.

---

## Qué cambió respecto del PRD del 7-dic

| Tema | 7-dic | Ahora (21-dic) |
|---|---|---|
| Cuenta del TENS | Propia: llave de app, código de activación y PIN (`tens.Persona`) | La misma de Kaptus, con rol TENS |
| Pacientes | Censo por un puente desde Google, sin nombre | El censo del RCE en el mismo servidor, con nombre como Kaptus |
| Pérdidas | Seis tipos fijos | Diuresis y «otra» con nombre libre en mL |
| Hoja de papel | Se reemplazaba la hoja oficial | Ya no existe; se reemplaza el papel propio de cada TENS |
| Autorización de la jefatura | Pendiente (P06 del 7-dic) | Conversada y aprobada, de palabra (Manuel, 21-dic) |
| Horas de turno | Supuesto 08:00/20:00 | 08:00 y 20:00 para todo el sistema (Manuel, 21-dic) |
| Orden del resumen para ALMA | Pendiente | Temperatura → diuresis → otras pérdidas → pertenencias |
| Temperatura en el PC | No estaba | Tabla y gráfico en la ficha del paciente (con Diego) |
