# Ronda de exámenes — diseño corto

**Estado:** borrador para aprobación de Manuel · **Fecha:** 15-dic-2026 · **Base:** `develop` = `86d9e18`
**Cuándo se programa:** después del corte a Django, o antes solo si Manuel lo acuerda con Diego (es función nueva, no arreglo).

## 1 · Para qué

Hoy los exámenes se revisan cama por cama: se abre cobas desde un PC del hospital, se busca por RUT, se copian los
valores y se pegan en el RCE. La sesión de cobas vence rápido y al vencer hay que volver a escribir usuario y clave
(Manuel, 15-dic-2026). Revisar las camas salteadas durante el turno multiplica esos reingresos.

La ronda junta todas las camas en una sola pasada: se entra a cobas una vez y se recorren de corrido, antes de que la
sesión venza por inactividad.

## 2 · Objetivos, no-objetivos y lo que sería un fracaso

**Objetivos**
- **O1** Revisar los exámenes de todas las camas ocupadas en una sola sesión de cobas.
- **O2** Que pasar de una cama a la siguiente cueste un clic o una tecla.
- **O3** Que un informe pegado en la cama equivocada no se guarde.
- **O4** Que los valores numéricos queden guardados (Manuel, 15-dic-2026), en dos grupos:
  - **los 18 de la atención clínica**, que son los que ven y usan los kinesiólogos;
  - **los demás exámenes de un catálogo**, guardados para estudios y sin mostrarse en la atención.
  El texto del informe y la identidad no se guardan.

**No-objetivos**
- **NO1** Kaptus no guarda la clave de cobas, no ingresa solo y no mantiene viva la sesión.
- **NO2** No va en el celular: cobas solo responde dentro de la red del hospital.
- **NO3** No incluye el aviso de valores de riesgo (Hb < 7, K⁺ alterado…) pedido por Álvaro el 19-nov; queda para una
  segunda versión.
- **NO4** No toca la tabla de laboratorio que ya existe (ver §3): los 18 valores siguen ahí, igual que hoy. Los
  exámenes extra van a **una tabla nueva** (R7c).
- **NO7** No se captura nada que no esté en el catálogo: ni números sueltos ni texto libre del informe.
- **NO6** No incluye la exportación para estudios. Los datos quedan listos para ella: una fila por toma, con código
  de paciente, fecha y hora, sin RUT ni nombre.
- **NO5** No resuelve el examen urgente a mitad de turno: ese sigue pidiendo entrar a cobas.

**Sería un fracaso, aunque funcione**
- Que los exámenes del paciente A queden en la cama B.
- Que el RUT se vea en pantalla, quede en una dirección, en el historial o en un registro.
- Que el texto del informe se guarde o salga del PC.

## 3 · Lo que ya existe y se reutiliza

| Pieza | Dónde vive | Qué aporta |
|---|---|---|
| Lista de camas ocupadas con flechas ↑ ↓ | `src/medico/MedicoPc.tsx` | El recorrido cama a cama |
| Botón que copia el RUT y abre cobas (`conLis`) | `src/celular/AbrirConRut.tsx` | Copiar antes de abrir; solo en PC del hospital |
| RUT de todas las camas en memoria, refrescado cada 3 min | `src/celular/pacientesRce.ts` | «Siguiente» copia sin esperar al servidor |
| Lector de informes (pH, PaCO2, PaO2, HCO3, EB, lactato, SatO2, FiO2, PaFi, Hb, Hto, Na, K, PCR, leucocitos) | `src/core/informe-lab.ts`, `src/celular/LectorInforme.tsx` | Sacar los valores del texto pegado |
| Guardado de un informe pegado (`GSA_PEGAR`) | `servidor/rce/logica/gases.py` `pegar` | Una fila por toma en `GSA_IMPORTADAS`: código de paciente, cama, fecha, hora, turno, quién la pegó y 18 valores (pH, PaCO2, PaO2, HCO3, EB, SatO2, FiO2, PaFi, lactato, Hb, Hto, plaquetas, INR, K, Na, glicemia, PCR, leucocitos). Sin RUT ni nombre. El mismo informe pegado dos veces no crea otra fila |
| Lectura de las tomas de un día (`GET_GSA_DIA`) | `servidor/rce/logica/gases.py` `del_dia` | Saber con una llamada qué camas ya tienen toma hoy |

Tres cosas que hoy faltan o no calzan:

- El lector descarta el texto sin mirar de quién es, y el servidor solo comprueba que el paciente enviado sea el de
  la cama. Nada impide pegar el informe de otro paciente.
- La app no usa `GSA_PEGAR`: el celular guarda por la escala GSA, que no tiene Hto ni Na (`LAB_A_GSA`). Por ese
  camino se perderían valores.
- El lector no lee plaquetas, INR ni glicemia, que la tabla sí guarda; y del informe saca solo la hora, no la fecha.

## 4 · Caminos considerados

| Camino | Qué cuesta | Decisión |
|---|---|---|
| **A · Vista nueva en Kaptus, en el PC** | Reutiliza las piezas de arriba; hay que llevar el lector del celular al PC y ampliarlo | **Elegido** |
| B · Dentro de la pantalla del RCE (donde se pensó el capturador «Pegar examen») | El RCE de Diego está congelado y la pantalla de Django es la suya adaptada; habría que rehacer lista, copiado y lector | Descartado |
| C · En el celular | cobas no responde fuera de la red del hospital | Imposible |
| D · Que Kaptus entre solo a cobas o mantenga la sesión | La clave del hospital saldría a un servidor externo y se saltaría una protección del laboratorio | Descartado por seguridad |

El camino A lo propuso Claude y Manuel no lo objetó; queda confirmado al aprobar este documento.

## 5 · Cómo se ve

```
Ronda de exámenes · turno día                      2 de 12 listas
─────────────────────────────────────────────────────────────────
 ✔ Cama 1 · J.P.    gases 07:40
 ✔ Cama 2 · M.A.    sin exámenes nuevos
 ▶ Cama 3 · R.S.    RUT copiado: pégalo en cobas
      [ Pega aquí el informe ]
      pH 7,38 · PaCO2 41 · PaO2 88 · Lactato 1,2 · Hb 9,1 · K 4,0
      + 6 valores más, guardados para estudios
      [Guardar y siguiente]  [Sin exámenes nuevos]  [Saltar]
 ○ Cama 4 · L.T.
```

## 6 · Reglas

- **R1** La ronda aparece solo donde hoy aparece el botón de cobas: un PC del hospital con la dirección del
  laboratorio configurada.
- **R2** La usa quien puede anotar evaluaciones. El médico no (su perfil es de solo lectura).
- **R3** Al entrar se copia el RUT de la primera cama pendiente. «Guardar y siguiente», «Sin exámenes nuevos» y
  «Saltar» copian el de la cama que sigue. El RUT nunca se muestra, salvo el aviso que ya existe cuando el navegador
  no deja copiar.
- **R4** El texto pegado trae el RUT del paciente (Manuel, 15-dic-2026). Antes de mostrar valores, el PC busca en el
  texto el RUT de la cama, normalizado igual que el servidor (solo dígitos y K, sin ceros a la izquierda):
  - **está** → muestra los valores y habilita Guardar;
  - **el texto trae otro RUT y no el de la cama** → no muestra valores, no guarda y avisa «Este informe es de otro
    paciente»;
  - **el texto no trae ningún RUT** → no guarda y pide copiar el informe completo, con el encabezado;
  - **la cama no tiene RUT** (paciente NN, con código o número de ficha) → pide confirmar a mano mostrando cama e
    iniciales.
- **R5** La comparación ocurre en el PC. El texto del informe y el RUT leído de él no se guardan, no se envían y no
  se escriben en ningún registro; al servidor solo viajan los valores, contra el código del paciente.
- **R6** La PaFi sigue la regla que ya tiene el lector: el «PO2 / FIO2» de cobas viene 100 veces más chico y se
  corrige; si no viene, se calcula con la PaO2 y la FiO2.
- **R7** Los 18 valores de la atención clínica se guardan con `GSA_PEGAR`, en la tabla de laboratorio del servidor.
  No se usa la escala GSA del celular, que pierde Hto y Na. El lector se amplía a plaquetas, INR y glicemia para
  cubrir los 18. Son los únicos que se muestran en la ronda, la tarjeta y la hoja.
- **R7c** Los exámenes extra salen de un **catálogo**: una lista con el nombre del examen, cómo aparece escrito en
  cobas, su unidad y un rango de valores creíbles. El lector guarda solo lo que calza con el catálogo; lo demás del
  texto se bota. Así un número que no es examen (RUT, edad, número de ficha o de orden, teléfono, rango de
  referencia) nunca queda guardado. Agregar un examen es agregar una línea al catálogo, sin cambiar la base.
  - Se guardan en una tabla nueva, **una fila por examen y por toma**: código de paciente, toma, fecha, hora, código
    del examen, valor y unidad. Sin RUT, sin nombre y sin texto libre.
  - Un valor fuera del rango creíble no se guarda y se avisa: lo más probable es que se leyó la columna equivocada.
  - En la ronda solo se muestra cuántos se guardaron («+ 6 valores más»), no los valores.
- **R7b** Cada toma se guarda con la **fecha y la hora del informe**, no con las del momento en que se pegó: sin eso
  el seguimiento y los estudios quedarían con tiempos falsos. El lector se amplía para leer la fecha. Vale la regla
  del 14-dic-2026: una toma fuera del rango de hospitalización se rechaza en el servidor.
- **R8** Una cama queda «lista» si tiene una toma guardada hoy (`GET_GSA_DIA`, una llamada para todas las camas) o
  se marcó «Sin exámenes nuevos». Esa marca vive solo en ese PC y dura el turno.
- **R9** La ronda se puede dejar y retomar. Al salir o terminar se vacía el portapapeles (mejor esfuerzo: el
  navegador puede no permitirlo).

De Manuel (15-dic-2026): los valores numéricos sí se guardan; para la atención clínica bastan los 18; hay más que
se pueden guardar para estudios. De Claude, para que Manuel las corrija: R4 (texto sin RUT bloquea; cama sin RUT
confirma a mano), R7b, R7c (catálogo, tabla nueva de una fila por examen, rango creíble), R8 y R9.

**Pendientes (decide Manuel)**
- **P1 · Gas venoso.** El lector lo detecta y hoy solo avisa; la tabla no tiene dónde marcarlo. Guardado sin marca,
  un estudio mezclaría PaO2 y PaFi venosas con arteriales. *Propuesta: agregar una columna «tipo de muestra» y no
  calcular PaFi en un gas venoso. Mientras no se decida, la ronda no guarda gases venosos.*
- **P2 · Qué exámenes entran al catálogo.** Manuel no los precisó. La lista se arma con la prueba V1: se anotan los
  nombres y las unidades tal como salen en cobas (solo los rótulos, ningún dato de paciente) y Manuel marca cuáles
  entran. *Mientras tanto: el catálogo parte vacío y la ronda guarda solo los 18.*
**Resuelto por Manuel (15-dic-2026) · datos para estudios**
- Para usar los datos en un estudio hay que pedir una dispensa al comité de ética del hospital, y la pide **cada
  investigador**. Kaptus provee los datos ordenados de la estadía de los pacientes: «algo cercano a REDCap».
- Por eso el catálogo lo define la unidad y puede ser amplio: el fin es el registro ordenado de la estadía, no una
  pregunta de estudio en particular.
- Lo que esto le deja a la plataforma (propuesta de Claude, para el diseño de la exportación, que no es parte de
  este documento): quien entrega los datos responde por a quién se los entrega. Una salida para estudios debería
  pedir el documento del comité, ir sin RUT ni nombre y con un código propio del estudio, y quedar anotada (quién,
  qué y con qué aprobación).

## 7 · Antes de programar

- **V1** Probar en un PC del hospital, con el lector que ya existe, que el texto copiado de la pantalla de cobas se lee
  bien: el lector se hizo para texto de informe tipo PDF. La prueba se hace allá, sin sacar el texto del hospital.
- **V2** Ver en ese mismo texto si aparece más de un RUT (por ejemplo, el de quien pidió el examen). Si aparece, R4
  se mantiene como está: basta que el RUT de la cama esté en el texto.

- **V3** Django no tiene hoy la lectura de exámenes que usa el celular (acción `examenes`, que se le pide al RCE de
  Diego). Para que lo guardado en la ronda se vea en la consulta de la cama después del corte, esa lectura tiene que
  existir en Django. Confirmar si ya está en el plan de la mudanza antes de dar la ronda por completa.

## 8 · Lo que queda a quien lo programe

- Dónde entra la vista en el menú de la estación y sus atajos de teclado.
- Si el lector se comparte entre celular y PC o se extrae a un componente común.
- Las pruebas: los cuatro casos de R4, la regla de R6, que los 18 valores lleguen a la tabla (R7), que la fecha y la
  hora sean las del informe (R7b), que un número fuera del catálogo (RUT, edad, ficha, rango de referencia) nunca se
  guarde (R7c), y que ni el texto ni el RUT lleguen a una llamada al servidor.
- El orden de entrega: la ronda con los 18 valores no necesita cambiar la base; el catálogo y su tabla nueva sí
  (una migración, con ensayo sobre copia antes de producción). Pueden salir en dos PR.
