# PRD — Revisión de equipos obligatoria en el turno noche

**Estado:** Aprobado por Manuel el 30-dic-2026 (camino A); acuerdo de Diego informado por Manuel el mismo día · **Dueño:** Manuel Fuentes · **Creado:** 30-dic-2026

**Alcance:** la app del celular de kinesiología: el primer control de cada paciente en el turno noche.
**NO toca:** TENS, médicos, el RCE del PC, los plazos de cambio de cada filtro ni el turno día.

## 1 · Resumen

- **Hoy:** revisar el ventilador y las fechas de HME, TrachCare y HEPA es voluntario. Se olvida, y se olvida anotar el cambio.
- **Después:** de noche, el primer control de cada paciente parte por esa revisión. Se hace una vez por paciente y por noche; sin ella no se entra al control.

## 2 · La historia

*Escena tipo, armada con lo que contó Manuel; no es un caso registrado.*

**ANTES.** Son las 21:30. La kinesióloga de noche abre la cama 5, anota el control y pasa a la siguiente. El HME se cambió ayer,
pero nadie lo anotó. Kaptus cuenta desde una fecha vieja: avisa un cambio que ya se hizo o, peor, calla uno que falta. Nadie lo nota,
porque nada obligó a mirar.

**DESPUÉS.** Abre la cama 5 y Kaptus le muestra primero cuatro cosas: ventilador en sala, HME, TrachCare y HEPA. Mira las etiquetas,
confirma dos fechas y corrige la del HME. Tarda poco y entra al control. En los demás controles de la noche no se le vuelve a pedir.
El conteo parte de fechas reales y avisa cuándo toca cambiar.

## 3 · Objetivos y no-objetivos

- **O1.** Ningún paciente recibe su primer control de la noche sin la revisión completa.
- **O2.** Cada filtro que corresponde queda con su fecha de inicio vista en la etiqueta, para que el conteo sea correcto.
- **O3.** Se pide una sola vez por paciente y por noche, aunque cambie el colega que lo controla.
- **NO1.** No obliga a *cambiar* el filtro en ese momento: obliga a *revisarlo*. Si está vencido, avisa.
- **NO2.** No crea un registro paralelo: usa la Ronda de equipos y los cambios de filtro que ya existen.

## 4 · Cómo funciona hoy y cómo va a funcionar

**Hoy**

```
Abrir paciente ──► Control ──► Guardar
Ronda de equipos (menú aparte, voluntaria) ──► fechas ──► conteo y campana
```

**Después**

```
Abrir paciente ──► ¿es de noche y falta la revisión? ── no ──► Control ──► Guardar
                                  │ sí
                                  ▼
                     Revisión de equipos ──► Control
```

**Boceto de la revisión** (orientativo)

```
Cama 5 · Revisión de equipos (turno noche)
Ventilador en sala   Servo U 3, en uso     [Coincide] [Cambiar]
HME                  anotada 29-12         [Coincide] [Otra fecha] [No se ve]
TrachCare            anotada 28-12         [Coincide] [Otra fecha] [No se ve]
HEPA                 sin anotar                       [Escribir]   [No se ve]
                     [Continuar al control]   ← se activa al responder todo
```

**Lo que ya existe y se reutiliza**

- La Ronda de equipos: revisa el ventilador y las tres fechas, y viaja al RCE.
- El conteo: HME 2 días; TrachCare y HEPA 3 días. Avisa «vence hoy» y «vencido».
- Las reglas de qué filtro corresponde según vía aérea, humidificación y ventilador.

**Lo que hay que corregir para que funcione**

- **El atajo de un toque.** La Ronda permite confirmar una cama, o un sector entero, sin mirar ninguna fecha, y queda «revisada». Si eso
  valiera, la exigencia se saltaría sola. El atajo sigue existiendo, pero no cuenta como revisión de la noche.
- **La fecha entre las 20:00 y las 21:00.** Desde las 20:00 la etiqueta lleva la fecha del día siguiente. En horario de verano, la Ronda
  no ofrece esa fecha hasta las 21:00, justo al empezar la noche (visto en el código, no probado en un teléfono).

## 5 · Los datos

- **Disparador:** abrir el control de un paciente entre las 20:00 y las 08:00. Manda la hora del reloj, no la hora escrita en el control.
- **Por paciente, la revisión:** es la Ronda de equipos de siempre, con una marca nueva que dice «completa: se respondió cada elemento».
- **Por filtro, la fecha de inicio:** la de la etiqueta. Si se corrige, se guarda como el cambio de filtro de hoy y manda la última anotación.
- **Candado de «una sola vez»:** si ya hay una revisión completa de ese paciente en esa noche, no se vuelve a pedir.
- **Servidor y base de datos:** no se esperan cambios. Al programar se comprueba que la marca nueva llegue a los demás teléfonos.

## 6 · Reglas, promesas y pendientes

- **R1.** Solo se exige en el turno noche (20:00 a 08:00).
- **R2.** El ventilador en sala se confirma en todos los pacientes, porque el ventilador vive en la cama aunque no se use.
- **R3.** De los filtros se pide solo lo que corresponde. Sin tubo ni traqueostomía, ninguno. Con humidificación activa, no hay HME. Sin
  ventilador conectado, no hay HEPA.
- **R4.** El HEPA de los PB y AVEA es uno por estadía: se muestra, pero no se pide fecha.
- **R5.** Cada elemento se responde por separado. No hay botón de «todo igual».
- **R6.** La fecha anotada se muestra, pero nunca se da por confirmada sola. Si no hay fecha, hay que escribirla.
- **R7.** Si la etiqueta falta o no se lee, se responde «No se ve». Permite seguir y deja el filtro como pendiente por cambiar en la campana.
  Así nadie inventa una fecha para poder avanzar.
- **R8.** La fecha no puede ser posterior a la que corresponde escribir a esa hora.
- **R9.** Un filtro vencido no frena el control: queda avisando hasta que se anote el cambio.
- **R10.** Vale la revisión completa de cualquier colega en esa noche, también la hecha desde la Ronda de equipos.
- **R11.** Solo se detiene el control (y su pestaña APK). Eventos, PVE y el código de paro siguen abiertos siempre.

- **R12.** La PVE no se bloquea: ahí se anota el control inmediato post extubación, que tiene plazo. Es la única excepción a O1; la
  revisión se pide en el control siguiente. *(Precisión del plan.)*
- **R13.** Si la sala no tiene ventilador anotado, se responde «Sin ventilador en sala» o se agrega. Si el
  RCE tiene un equipo en esa cama, se ofrece ese. Si el paciente está conectado, hay que anotar el ventilador. *(Precisión del plan.)*
- **R14.** Si dan las 20:00 con un control abierto, aparece la revisión y lo escrito se conserva. *(Precisión del plan.)*
- **R15.** Las fechas de los filtros se muestran completas, como 30-12-2026, y junto a ellas cuándo toca cambiar. *(Manuel, 30-dic-2026.)*
- **R16.** No se acepta una fecha de más de 60 días: es un mes o un año mal escrito. *(Propuesta; por confirmar.)*

**Promesas**

- Una sola vez por paciente y por noche.
- Funciona sin señal. Si dos teléfonos están sin señal, puede pedirse dos veces; nunca se pierde una revisión.
- Si había un control a medio escribir, no se borra.
- Una revisión a medias no cuenta y no deja entrar al control.

**Pendientes de decisión**

- **P01. Resuelto (Manuel, 30-dic-2026):** se exige al abrir el control.
- **P02 (Manuel y Diego). Resuelto el 30-dic-2026.** Es una regla clínica nueva y el repositorio pide el acuerdo de ambos: Manuel informó en el chat que Diego la aprobó.
- **P03. Resuelto (Manuel, 30-dic-2026):** eligió «Al abrir» y no «Solo con tubo o TQT»; se mantiene R2.

**Límite conocido:** el aviso de «No se ve» dura hasta el fin del turno, como todo hallazgo de la Ronda. La noche siguiente se vuelve a pedir.

## 7 · Caminos considerados

| Camino | A favor | En contra |
|---|---|---|
| **A. Pantalla previa al control** (recomendado) | Cumple literalmente «que no te permita avanzar». Se mira la etiqueta al llegar a la cama | En una urgencia hay que responder antes de anotar |
| **B. Sección dentro del control, exigida al guardar** | Se pueden escribir los signos vitales primero | Se descubre al final, lejos de la cama; invita a responder sin mirar |
| **C. Solo un recordatorio más visible** | Es lo más simple | Sigue siendo opcional: no resuelve el olvido |

## 8 · Cómo se sabrá que quedó bien

- [ ] A las 21:00, el primer control de un paciente con tubo muestra la revisión y no deja pasar.
- [ ] Al completarla se entra al control, y el segundo control de esa noche ya no la pide.
- [ ] A las 02:00 sigue valiendo la revisión de las 21:00; la noche siguiente se pide de nuevo.
- [ ] A las 15:00 no se pide.
- [ ] Confirmar la cama con el atajo de un toque no evita la revisión.
- [ ] Con vía aérea natural solo se pide el ventilador.
- [ ] «No se ve» deja seguir y el filtro aparece por cambiar en la campana.
- [ ] A las 20:30 se puede anotar la fecha del día siguiente.
- [ ] Un control a medio escribir sigue ahí después de la revisión.
- [ ] Con la revisión pendiente, Eventos, PVE y el código de paro abren igual.
