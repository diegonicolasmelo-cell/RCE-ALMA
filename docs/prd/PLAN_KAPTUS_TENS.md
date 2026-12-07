# Kaptus TENS · Plan de construcción

> **Para quien ejecute:** cada tarea la toma un agente nuevo, con pruebas primero. Los pasos usan casillas `- [ ]`.
> Nadie hace `git commit` salvo quien orquesta. Lee el PRD antes de tu tarea: este plan lo da por sabido.

**Meta:** una segunda PWA en este repositorio, «Kaptus TENS», donde los TENS anotan temperatura y pérdidas por
paciente, con sumas por turno, por día de balance y desde el ingreso, curva de temperatura, modo sin conexión y un
servicio propio en Apps Script.

**Arquitectura:** núcleo puro en `src/tens/core` (sin React ni red), capa de datos en `src/tens/datos` (Dexie + cola +
HTTP), pantallas en `src/tens/ui`, y el servicio en `backend/tens-apps-script` partido en `Logica.gs` (JavaScript
puro, probado con vitest) y `Codigo.gs` (pegamento con Sheets). Un servidor de ensayo en Node usa la misma `Logica.gs`
para desarrollar y probar sin producción.

**Pila:** la del repo: React 18, TypeScript estricto, Vite, vite-plugin-pwa, Dexie, vitest, fake-indexeddb, Playwright
(global, como `e2e/flujo.cjs`). Sin dependencias nuevas.

**Especificación:** `docs/prd/PRD_KAPTUS_TENS.md`.

## Restricciones globales

- No se modifica nada de `src/core`, `src/datos`, `src/celular`, `src/estacion`, `src/medico`, `src/app` ni
  `backend/apps-script`. Se puede **importar** de `src/core` y `src/datos/config.ts`. Únicas ediciones a archivos
  existentes: `vite.config.ts` (una línea, tarea 7), `package.json` (scripts), `tsconfig.json` (include),
  `.github/workflows/*.yml` (un paso).
- `npm run check` y `npm run build` del Kaptus actual siguen en verde (PRD §8, O7).
- Ningún tipo, tabla, respuesta ni pantalla lleva nombre, RUT, edad exacta ni diagnóstico (PRD NO4).
- Textos de pantalla y comentarios en español. Mediciones ausentes son `null`, nunca `0`.
- Valores por defecto de los pendientes: turno día 08:00, noche 20:00 (P02); «24 horas» = día de balance (P03); clases
  DIURESIS, VOMITO, DEPOSICION, DRENAJE, SNG, OTRA; confirmar bajo 34 °C, sobre 41 °C, sobre 2.000 mL; doble
  anotación dentro de 30 min (P04); se entra con correo (P05). Todos viven en un solo objeto de configuración.
- P01 sin resolver: el origen del censo es **solo** el censo de ensayo. La lectura desde el RCE queda apagada y sin
  programar contra un contrato que no existe.
- Base local `kaptus-tens`; claves de `localStorage` con prefijo `kaptus-tens:`. Nunca `upc-pulse`.

## Foco de revisión

1. Registro con hora del control 07:50 guardado a las 08:10 → cuenta en el turno de noche que terminó, no en el día.
2. Dos teléfonos sin señal corrigen el mismo registro → vale la última recibida por el servidor; ninguna suma doble.
3. Reenvío del mismo lote tras un corte → cero duplicados y la respuesta vuelve a decir «aceptado».
4. Paciente egresado con registros en cola → se aceptan; los posteriores a su salida quedan `revisar: true`.
5. Reloj del teléfono atrasado 20 min → la app avisa y no deja anotar.

Cada uno tiene su prueba en la tarea dueña (2, 4, 4, 4 y 3 respectivamente).

## Contrato compartido (lo usan todas las tareas)

```ts
// src/tens/core/tipos.ts
export type ClasePerdida = "DIURESIS" | "VOMITO" | "DEPOSICION" | "DRENAJE" | "SNG" | "OTRA";
export interface RegistroTens {
  id: string;                    // uuid creado en el teléfono
  pid: string;                   // identificador del paciente según el censo
  cama: number;                  // cama al anotar, solo referencia
  tipo: "TEMPERATURA" | "PERDIDA";
  horaControl: string;           // ISO; decide turno y día
  tempC: number | null;          // un decimal
  clase: ClasePerdida | null;
  ml: number | null;             // entero > 0 si fue medida
  noMedida: string | null;       // cantidad o aspecto, máx. 60 caracteres
  obs: string | null;            // máx. 140
  autor: string;                 // lo fija el servidor desde la sesión
  corrige: string | null;        // id del registro que reemplaza
  anulado: boolean;              // true = este registro anula a `corrige`
  motivo: string | null;
  recibidoEn: string | null;     // ISO del servidor; null mientras no sube
  revisar: boolean;              // R23
}
export interface PacienteTens {
  pid: string; cama: number; ingreso: string; sexo: "M" | "F" | null;
  rangoEdad: string; ocupando: boolean; vistoEn: string;
}
export interface ConfigTens {
  horaDia: number; horaNoche: number; tempMin: number; tempMax: number; mlMax: number;
  minutosDoble: number; minutosReloj: number; horasAtras: number;
}
export const CONFIG_POR_DEFECTO: ConfigTens =
  { horaDia: 8, horaNoche: 20, tempMin: 34, tempMax: 41, mlMax: 2000, minutosDoble: 30, minutosReloj: 5, horasAtras: 24 };
```

Protocolo HTTP: `POST` a la URL del servicio, cuerpo JSON enviado como `text/plain`, siempre con `llave` (la llave de
la unidad TENS) y `accion`:

| accion | pide | responde (`ok: true`) |
|---|---|---|
| `entrar` | `correo`, `pin` | `sesion`, `vence`, `persona {nombre, rol}`, `config`, `servidorEn` |
| `activar` | `correo`, `codigo`, `pin` | igual que `entrar` |
| `sincronizar` | `sesion`, `registros[]`, `desde` | `aceptados[]`, `rechazados[{id, motivo}]`, `novedades[]`, `hasta`, `pacientes[]`, `censoEn`, `totales`, `config`, `servidorEn` |
| `salir` | `sesion` | — |

Errores: `{ok: false, error}` con `LLAVE`, `PIN`, `BLOQUEADA`, `SIN_ACTIVAR`, `CODIGO`, `SESION`, `SOLO_LECTURA`,
`OCUPADO_REINTENTAR`, `DESACTIVADA`. `desde` y `hasta` son horas de recepción del servidor. `totales` es
`Record<pid, Totales>` (tarea 2).

---

### Tarea 1 · Núcleo: tipos y tiempo

**Archivos:** crear `src/tens/core/tipos.ts`, `src/tens/core/tiempo.ts`, `src/tens/core/tiempo.test.ts`; añadir
`"src/tens"` no hace falta en `tsconfig.json` (ya incluye `src`).

**Produce:**
`turnoTens(f: Date, c: ConfigTens): { clave: string; tipo: "DIA" | "NOCHE"; inicio: Date; fin: Date }` y
`diaBalance(f: Date, c: ConfigTens): { inicio: Date; fin: Date }` (del inicio del turno día al siguiente).

- [ ] Pruebas: 07:50 → `NOCHE` con clave del día anterior; 08:00 → `DIA`; 19:59 → `DIA`; 20:00 → `NOCHE`; 03:00 del
  día 8 → clave `…-07:NOCHE`; `diaBalance` de las 02:10 del día 8 empieza el 7 a las 08:00 y termina el 8 a las 08:00;
  con `horaDia: 9, horaNoche: 21` las 08:30 son `NOCHE`.
- [ ] Verlas fallar: `npx vitest run src/tens/core/tiempo.test.ts`.
- [ ] Escribir `tipos.ts` (el contrato de arriba, literal) y `tiempo.ts`. Formato de clave igual que
  `src/core/turnos.ts` (`YYYY-MM-DD:DIA`).
- [ ] Verlas pasar.

### Tarea 2 · Núcleo: vigentes, sumas y frescura

**Archivos:** crear `src/tens/core/vigentes.ts`, `sumas.ts`, `frescura.ts` y sus `.test.ts`.

**Consume:** tarea 1. **Produce:**

```ts
vigentes(regs: readonly RegistroTens[]): RegistroTens[]
interface Suma { ml: number; porClase: Record<ClasePerdida, number>; sinMedir: Record<ClasePerdida, number> }
interface Totales { turno: Suma; dia: Suma; ingreso: Suma }
totales(regs: readonly RegistroTens[], p: PacienteTens, ahora: Date, c: ConfigTens): Totales
interface Frescura { hasta: string | null; incompleto: boolean; motivo: "PENDIENTES" | "SIN_NOVEDADES" | null }
frescura(pendientesPropios: number, ultimaSincronizacion: string | null, ahora: Date, minutosTolerancia?: number): Frescura
serieTemperatura(regs: readonly RegistroTens[], desde: Date, hasta: Date): { t: Date; tempC: number }[]
```

`vigentes`: cada cadena `corrige` se resuelve al último eslabón; entre dos correcciones del mismo registro vale la de
`recibidoEn` mayor (sin `recibidoEn` = más nueva que cualquiera recibida; empate por `id`); si el vigente tiene
`anulado: true` la cadena desaparece. `totales` suma solo `PERDIDA` vigentes con `ml`; `ingreso` desde `p.ingreso`.

- [ ] Pruebas: tres diuresis de 100, 200 y 350 en el turno → `turno.ml === 650` y `porClase.DIURESIS === 650`;
  deposición sin medir → `sinMedir.DEPOSICION === 1` y `ml` no cambia; corrección de 350 a 150 → 450; anulación → se
  descuenta; cadena de dos correcciones → vale la última; dos correcciones rivales → vale la de `recibidoEn` mayor;
  con `ahora` a las 08:10, un registro de las 07:50 no entra en `turno` ni en `dia` (pertenece a la noche y al día de
  balance anteriores) y sí en `ingreso`; registro anterior a `p.ingreso` no suma en `ingreso`;
  `frescura(1, …)` → `incompleto: true, motivo: "PENDIENTES"`; sin novedades hace 6 min → `SIN_NOVEDADES`.
- [ ] Verlas fallar, implementar, verlas pasar: `npx vitest run src/tens/core`.

### Tarea 3 · Núcleo: validación y censo

**Archivos:** crear `src/tens/core/validar.ts`, `censo.ts`, `index.ts` (reexporta todo el núcleo) y pruebas.

**Produce:**

```ts
type Veredicto = { tipo: "OK" } | { tipo: "CONFIRMAR"; avisos: string[] } | { tipo: "RECHAZO"; motivo: string }
validar(b: Omit<RegistroTens, "id" | "autor" | "recibidoEn" | "revisar">, ahora: Date, c: ConfigTens): Veredicto
posibleDoble(regs: readonly RegistroTens[], nuevo: Pick<RegistroTens, "pid" | "clase" | "horaControl">,
             yo: string, c: ConfigTens): RegistroTens | null
relojDesfasado(servidorEn: string, ahoraLocal: Date, c: ConfigTens): boolean
rangoEdad(edad: number | null): string
pacienteDesdeCenso(fila: unknown, vistoEn: string): PacienteTens | null   // null si la forma no es la esperada
```

Rechazo: hora futura; más de `horasAtras` atrás; temperatura sin valor; pérdida sin `ml` ni `noMedida`; `ml` no entero
o ≤ 0; temperatura fuera de 25–45. Confirmar: bajo `tempMin`, sobre `tempMax`, sobre `mlMax`, hora anterior al turno en
curso. `rangoEdad`: usa los mismos tramos que `rangoEdad` de `src/core` (búscalos; no inventes otros).
`pacienteDesdeCenso` descarta cualquier campo que no sea de `PacienteTens`.

- [ ] Pruebas con los valores exactos: 33,9 → CONFIRMAR; 34,0 → OK; 41,1 → CONFIRMAR; 46 → RECHAZO; 2.001 mL →
  CONFIRMAR; hora +1 min → RECHAZO; −25 h → RECHAZO; diuresis de otra persona hace 10 min → `posibleDoble` la devuelve;
  la mía, o hace 31 min → `null`; reloj 20 min atrás → `true`, 4 min → `false`; fila de censo con `nombre` y `rut` →
  el resultado no tiene esas llaves; fila sin `pid` → `null`.
- [ ] Verlas fallar, implementar, verlas pasar.

### Tarea 4 · Servicio: lógica y pegamento

**Archivos:** crear `backend/tens-apps-script/Logica.gs`, `Codigo.gs`, `LEEME-MONTAJE.txt`,
`src/tens/servicio/logica.test.ts`, `src/tens/servicio/cargar.ts` (lee `Logica.gs` con `fs` y la evalúa con `node:vm`,
devuelve sus funciones).

`Logica.gs` es JavaScript sin globales de Apps Script: recibe un «almacén» y un reloj.

```js
// almacén: { leer(hoja) -> objetos[], agregar(hoja, objetos[]), reemplazar(hoja, objetos[]), prop(clave), ponerProp(clave, v) }
function tensProcesar(cuerpo, almacen, ahora, util)   // util: { sha256(texto) -> hex, uuid() }
function tensRefrescarCenso(almacen, ahora, filasOrigen)
function tensTotales(registros, paciente, ahora, config)
function tensArchivar(almacen, ahora)                  // R19
function tensCodigoActivacion(almacen, correo, util)   // devuelve el código en claro una sola vez
function tensDesbloquear(almacen, correo)
function tensDesactivar(almacen, correo)               // cierra sus sesiones (R21)
```

Hojas: `REGISTROS`, `ARCHIVO`, `CENSO`, `CENSO_ENSAYO`, `DOTACION`, `SESIONES`, `CONFIG`, `AUDITORIA`.
Reglas: PIN de 4 a 8 dígitos guardado como `sha256(sal + pin + pimienta)`; 5 fallos seguidos → `BLOQUEADA` (R14);
activación con código de un uso (R15); sesión de 13 horas (R16); `sincronizar` exige sesión vigente, fija `autor`
desde la sesión (R17) y `recibidoEn = ahora`; un `id` ya guardado va a `aceptados` sin escribirse otra vez; registro
de un `pid` desconocido → `rechazados` con `PACIENTE`; `pid` que ya no ocupa cama → se acepta, y si `horaControl` es
posterior a su `vistoEn` queda `revisar: true` (R23); corregir un anulado → `rechazados` con `ANULADO` (R12);
`CONFIG.escritura = false` → `SOLO_LECTURA`; `novedades` = registros con `recibidoEn > desde`, máximo 500, y `hasta` =
el mayor devuelto. `tensTotales` aplica las mismas reglas que la tarea 2 (reescritas en JS; la prueba las compara).
`Codigo.gs`: `doPost`, `LockService` alrededor de `sincronizar`, almacén sobre Sheets, disparador de un minuto para
`tensRefrescarCenso` leyendo `CENSO_ENSAYO`, menú «Kaptus TENS» en la planilla con activar, desbloquear, desactivar y
archivar. La lectura desde el RCE no se programa (P01): `CONFIG.origenCenso` solo admite `ENSAYO`.

- [ ] Pruebas (almacén en memoria): PIN correcto → sesión; 5 errados → `BLOQUEADA` y el sexto correcto sigue
  bloqueado; código de activación usado dos veces → `CODIGO`; mismo lote dos veces → una sola fila y `aceptados`
  completo las dos veces; `autor` enviado por el cliente se ignora; dos correcciones del mismo registro → ambas
  guardadas; egresado: registro anterior a `vistoEn` → `revisar: false`, posterior → `true`; sesión de una persona
  desactivada → `SESION`; respuesta de `sincronizar` sin las llaves `nombre`, `rut`, `edad`; `tensTotales` da lo mismo
  que `totales` del núcleo para un juego de 12 registros con correcciones y anulaciones; `tensArchivar` mueve solo
  registros de pacientes fuera del censo hace más de 7 días.
- [ ] Verlas fallar, implementar, verlas pasar: `npx vitest run src/tens/servicio`.
- [ ] `LEEME-MONTAJE.txt`: pasos para crear la planilla, pegar los dos archivos, crear la llave de la unidad, cargar
  la dotación y publicar. Sin llaves reales.

### Tarea 5 · Servidor de ensayo

**Archivos:** crear `scripts/tens-servidor-ensayo.cjs`; script `"tens:servidor"` en `package.json`.

**Consume:** `Logica.gs` (tarea 4), cargada igual que en las pruebas.

Servidor HTTP en el puerto `8791` (o `PUERTO`), CORS abierto, almacén en memoria, llave `ensayo`. Arranca con 6 camas
ocupadas de identificadores fijos (`pid-01`…`pid-06`), una persona `tens1@ensayo.cl` con PIN `1234` ya activada y
otra `tens2@ensayo.cl` igual. Rutas de control solo para pruebas: `POST /_ensayo/censo` (reemplaza el censo),
`POST /_ensayo/reloj` (fija la hora del servidor), `POST /_ensayo/apagar-censo`, `GET /_ensayo/registros`.

- [ ] Arrancarlo y comprobar con `curl` que `entrar` devuelve sesión y `sincronizar` devuelve 6 pacientes.

### Tarea 6 · Datos del teléfono

**Archivos:** crear `src/tens/datos/db.ts`, `api.ts`, `sesion.ts`, `sync.ts`, `conexion.ts` y pruebas con
`fake-indexeddb`.

**Consume:** núcleo y protocolo. **Produce:**

```ts
class BaseTens extends Dexie   // tablas: registros "id,pid,horaControl", pacientes "pid,cama", cola "++n,id", meta "clave"
interface ApiTens { entrar(correo, pin); activar(correo, codigo, pin); sincronizar(sesion, registros, desde); salir(sesion) }
crearApiTens(url: string, llave: string, fetchFn?: typeof fetch): ApiTens
anotar(db: BaseTens, borrador, quien: string): Promise<RegistroTens>     // una transacción: guarda y encola
class SincronizadorTens { constructor(db, api, alCambiar: () => void); ahora(): Promise<void>; iniciar(ms?: number): void; detener(): void }
estadoSync(db): Promise<{ pendientes: number; ultima: string | null; servidorEn: string | null; censoEn: string | null }>
leerConexion(): { url: string; llave: string } | null   // desde `#config?u=&a=` (reusar parsearHash de src/datos/config.ts) y localStorage
```

Reglas: la cola se vacía en lotes de 100; respuesta `OCUPADO_REINTENTAR` o error de red → reintento con espera
creciente hasta 60 s; `SESION` → se detiene y avisa para pedir PIN sin borrar la cola (R16); `aceptados` se sacan de la
cola; `rechazados` quedan marcados con su motivo y no se reintentan; las `novedades` se guardan por `id`; `pacientes`
reemplaza la tabla; `desde` avanza a `hasta`.

- [ ] Pruebas: `anotar` deja registro y cola en la misma transacción; sincronizar vacía la cola; fallo de red → la cola
  sigue y hay reintento; reenviar no duplica; `SESION` conserva la cola; novedades de otro teléfono aparecen en
  `registros`; un rechazado no se reintenta.
- [ ] Verlas fallar, implementar, verlas pasar: `npx vitest run src/tens/datos`.

### Tarea 7 · Pantallas y PWA

**Archivos:** crear `tens/index.html`, `vite.tens.config.ts`, `src/tens/main.tsx`, `src/tens/App.tsx`,
`src/tens/ui/{Conectar,Entrar,Camas,Paciente,Anotar,Resumen,Curva,BarraEstado}.tsx`, `src/tens/tens.css`,
`public-tens/` con íconos propios (derivar de `public/pwa-*.png` con otro color de fondo). Modificar `vite.config.ts`
(añadir `navigateFallbackDenylist: [/\/tens\//]` al bloque `workbox`), `package.json` (scripts `dev:tens`,
`build:tens`), `tsconfig.json` (`include` suma `vite.tens.config.ts`), `.github/workflows/desplegar.yml` y
`verificar.yml` (un paso `npm run build:tens` con el mismo `VITE_BASE`, después de `npm run build`).

`vite.tens.config.ts`: `root: "tens"`, `publicDir: "../public-tens"`, `base: (VITE_BASE ?? "/") + "tens/"`,
`build.outDir: "../dist/tens"`, `emptyOutDir: true`, alias `@core`, `VitePWA` con `name: "Kaptus TENS · Temperatura y
pérdidas"`, `short_name: "Kaptus TENS"`, `scope: "./"`, sin `start_url`, `navigateFallback: "index.html"`.
`build:tens` corre después de `build` (que vacía `dist`).

Pantallas (PRD §4): **Conectar** (sin conexión guardada: pide pegar el enlace); **Entrar** (correo y PIN; primer
ingreso con código); **Camas** (camas ocupadas en orden, sexo y rango de edad, última temperatura, mL del turno, y
arriba turno, persona, estado de sincronización, «cambiar de persona»); **Paciente** (tres totales con desglose por
clase y sin medir, sello «datos hasta HH:MM» y marca de incompleto, curva, lista de anotaciones con corregir y anular,
botones «Temperatura» y «Pérdida»); **Anotar** (teclado numérico propio, hora por defecto ahora y editable, clase,
conmutador «medida en mL / sin medir», aviso de doble anotación, diálogo de confirmación); **Resumen** (por clase y
luego temperaturas por hora, para turno y para día). **Curva:** SVG propio, eje vertical 35–41 °C con líneas cada
0,5 y cada grado, línea marcada en 37 y 38, eje horizontal de 24 horas con marca cada 2 horas y sombreado de la noche,
puntos unidos; desliza hacia atrás hasta el ingreso (R20). Paciente fuera del censo: solo lectura (R19). Reloj
desfasado: aviso a pantalla completa y sin botones de anotar (R25). Censo viejo: franja «lista de camas de las HH:MM»
(R18). Estilo: variables y tema de `src/estilos.css`; objetivos táctiles de 48 px o más.

- [ ] `npm run check`, `npm run build && npm run build:tens`; existen `dist/index.html`, `dist/tens/index.html` y
  `dist/tens/manifest.webmanifest` con `short_name` «Kaptus TENS».
- [ ] Con `npm run tens:servidor` y `npm run dev:tens`, recorrer a mano: entrar, anotar, ver totales y curva.

### Tarea 8 · Prueba de punta a punta

**Archivos:** crear `e2e/tens.cjs`; script `"e2e:tens"`.

Arranca el servidor de ensayo y `vite preview` sobre `dist`, abre dos contextos de Chromium en vista de teléfono y
comprueba, uno por uno, los diez puntos de PRD §8 más los cinco del foco de revisión. Imprime `OK`/`FALLA` por punto y
sale con código distinto de cero si alguno falla. Guarda capturas de Camas, Paciente, Anotar y Resumen en
`e2e/capturas-tens/` (ignorada por git).

- [ ] `npm run build && npm run build:tens && NODE_PATH=$(npm root -g) npm run e2e:tens` → todo `OK`.
- [ ] `NODE_PATH=$(npm root -g) npm run e2e` (el del Kaptus actual) sigue pasando.
