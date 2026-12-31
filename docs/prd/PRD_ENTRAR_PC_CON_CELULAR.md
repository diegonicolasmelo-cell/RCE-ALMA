# PRD — Entrar al PC confirmando con la huella en el celular

**Estado:** decisiones tomadas por Manuel el 20-dic-2026; queda un dato por confirmar (P06). Nada programado. · **Dueño:** Manuel Fuentes · **Redactó:** Claude.

**Alcance:** una segunda forma de entrar al RCE en el PC (`/rce/`), aprobando desde la app del celular con huella o Face ID.

**NO toca:** el ingreso con correo y contraseña, el código por correo, el PIN temporal, la entrada a Coordinación ni lo que
cada persona puede ver o escribir.

## 1 · Resumen

**Hoy:** la huella sirve solo en la app del celular. En el PC hay que escribir correo y contraseña, y el equipo la pierde seguido.

**Después:** el PC muestra un código de 6 números. La persona lo escribe en su app, confirma con su huella y el PC se abre.
La contraseña sigue ahí, en la misma pantalla, siempre.

## 2 · La historia

Camila es inventada; el dolor es el que contó Manuel el 20-dic-2026.

**ANTES.** Son las 21:10 y Camila recibe el turno. En el celular entra con el dedo hace semanas, así que ya no se acuerda de
su contraseña. El PC se la pide. Prueba tres veces, busca a Manuel por WhatsApp y espera un PIN nuevo con la primera evolución
sin escribir.

**DESPUÉS.** Camila toca «Entrar con mi celular» en el PC y aparece un número grande. Abre Kaptus, toca «Entrar en un PC»,
escribe el número y pone el dedo. El PC dice su nombre y muestra las camas. Si ese día dejó el celular en casa, escribe su
contraseña como siempre.

## 3 · Objetivos y no-objetivos

- **O1 · Entrar sin escribir la contraseña** en un PC de la unidad, en menos de 20 segundos.
- **O2 · Nadie aprueba la entrada de otro,** ni por error ni engañado.
- **O3 · Nadie puede molestar a otro con avisos.** El celular nunca pregunta algo que su dueño no empezó.
- **O4 · La contraseña sirve siempre,** con o sin celular, con esto encendido o apagado.
- **NO1** No reemplaza la contraseña ni elimina el código por correo.
- **NO2** No abre Coordinación: eso sigue teniendo su propia confirmación.
- **NO3** No deja un PC «recordado»: cada entrada se aprueba de nuevo.

## 4 · Cómo funciona hoy y cómo va a funcionar

**Hoy:** PC → correo y contraseña → sesión hasta el cambio de turno (09:00 o 21:00), con pausa a los 15 minutos sin uso.

**Después:**
1. En el PC, la persona toca «Entrar con mi celular». Aparece un código de 6 números que dura 2 minutos. No escribe su correo.
2. En la app, con su sesión abierta, toca «Entrar en un PC» y escribe el código.
3. La app dice: «Vas a abrir el RCE en el PC que muestra 482 915. Hazlo solo si estás frente a ese PC. Nadie de la unidad te va
   a pedir este número».
4. Confirma con la huella. El PC muestra su nombre y abre la misma sesión que con contraseña.

**Por qué es al revés que en Coordinación.** Allá el PC ya sabe quién está sentado (entró con su contraseña) y por eso puede
avisarle a su celular. Aquí el PC no sabe quién es. Si bastara escribir un correo para que le suene el celular a esa persona,
cualquiera con los correos del equipo podría mandarle avisos hasta que apruebe uno por cansancio. Al partir desde el celular
del dueño, ese aviso no existe.

### Qué se reutiliza del PR #158 y qué no

| Pieza | ¿Sirve? |
|---|---|
| Firma de la huella verificada por el servidor, atada a una sola solicitud y gastada al usarse | Sí, igual |
| El secreto que solo conoce el PC que pidió, guardado como huella digital; un solo uso; 2 minutos | Sí, igual |
| El PC que consulta cada 2 segundos y deja de hacerlo con la pestaña oculta | Sí, igual |
| «Solo con huella»: sin camino por PIN en el celular, y decide el servidor | Sí, igual |
| Las pruebas con firmas reales y el recorrido en navegador | Sí, como base |
| Los tres números para elegir | No: se escribe el código completo del PC |
| La app preguntando cada 5 segundos si hay una solicitud | No: la persona empieza desde la app |
| «No fui yo» y su castigo de 3 fallos | No: no hay solicitudes ajenas que rechazar |
| La tabla de solicitudes de Coordinación | No: esas filas nacen con una persona; estas nacen sin dueño. Tabla propia |
| La apertura de la sesión | No: se usa la del ingreso de `/rce/`, con la misma exigencia de firma activa |

## 5 · Los datos

- **Qué lo dispara:** tocar «Entrar con mi celular» en el PC.
- **Solicitud (tabla nueva):** la huella digital del secreto del PC, el código visible, la red desde donde se pidió, cuándo vence,
  quién la aprobó y su estado (esperando, aprobada, usada o vencida). Se borra a las 24 horas. El código y el secreto no se anotan en
  ningún registro.
- **Candados:** dos solicitudes vivas nunca comparten código; una aprobada abre un solo PC, una sola vez; la firma de la huella
  sirve para esa solicitud y ninguna otra.
- **Interruptor:** uno propio, apagado por defecto. Además exige la huella del servidor encendida. Apagado, el PC no muestra la opción.
- **Auditoría:** quién entró a un PC con su celular y cuándo, y los códigos errados agrupados.

## 6 · Reglas, promesas y pendientes

**Que nadie apruebe la entrada de otra persona**
- **R1** Solo aprueba quien tiene la sesión de la app abierta y pone una huella activada por esa misma persona. El PC queda a su nombre, nunca al de otro.
- **R2** Escribir el código no basta: la app muestra el aviso del paso 3 y recién entonces pide la huella.
- **R3** La opción solo aparece en un PC conectado a la red del hospital. Es la defensa contra el engaño: alguien que abra la página
  desde su casa no tiene un código que dictarle a nadie por teléfono.
- **R4** Al abrirse, el PC muestra el nombre en grande, y la app dice «Abriste el RCE en un PC» con el botón «Cerrar ese PC». Si alguien
  escribió el código del PC de al lado, se ve de inmediato y se deshace.
- **R5** Cinco códigos errados en 15 minutos: esa persona espera 15 minutos para usar esta vía. Su contraseña no se bloquea.

**PC compartidos**
- **R6** El PC no guarda quién entró ni el código. Al vencer, el número desaparece y hay que pedir otro.
- **R7** Entrar cierra la sesión que hubiera en ese PC, igual que hoy.

**Avisos para cansar**
- **R8** El celular nunca avisa ni pregunta por una entrada que su dueño no empezó. Sin avisos, no hay a quién cansar.
- **R9** Pedir muchos códigos desde una misma red tiene un tope alto, porque todo el hospital sale por una sola dirección. Pasado el tope,
  el PC pide la contraseña.

**Duración**
- **R10** La sesión del PC dura lo mismo que con contraseña: hasta el cambio de turno, con pausa a los 15 minutos sin uso.
- **R11** Cambiar la contraseña cierra también los PC abiertos así. Cerrar la app o quedarse sin batería después de entrar no cierra el PC.

**Sin señal o sin batería**
- **R12** El celular necesita conexión en el momento de confirmar. Si no tiene, la app lo dice y manda a usar la contraseña.
- **R13** Los campos de correo y contraseña están siempre a la vista en el PC, también mientras espera al celular.

**Promesas:** una solicitud abre un PC, una vez. El servidor decide, nunca la pantalla. Si algo falla, se entra con la contraseña. Apagar
el interruptor deja todo como hoy.

**Lo que no resuelve:** alguien dentro del hospital que convenza a una persona de escribir su número. R2 y R4 lo hacen visible, no
imposible. Y quien nunca usa su contraseña la olvida más: por eso el código por correo va primero.

### Decidido (Manuel, 20-dic-2026)

- **P01 · Empieza el celular.** La persona escribe en la app el número que ve en el PC. Es un paso más que tocar un aviso, pero nadie
  puede llenarla de avisos falsos.
- **P02 · Solo en los PC del hospital.** Desde la casa se entra con contraseña.
- **P03 · Sirve también para volver de la pausa de 15 minutos,** que es cuando más se escribe la contraseña.
- **P04 · Se escriben 6 números.** No piden permiso de cámara y funcionan en cualquier teléfono. El QR se puede sumar después.
- **P05 · Va después del código por correo** y con al menos dos semanas de huella en uso. Sin la huella encendida en el servidor y
  activada por cada persona, esto no funciona.

### Abierto

- **P06 · ¿La dirección de internet del hospital es siempre la misma?** Por confirmar; P02 depende de eso. Si cambia, la opción
  desaparece hasta corregirla y se usa la contraseña. No se programa hasta confirmarlo.
