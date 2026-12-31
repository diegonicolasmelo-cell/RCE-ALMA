# Revisión de equipos en el turno noche: plan de implementación

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** de noche, el primer control de cada paciente exige una vez revisar ventilador en sala y fechas de HME, TrachCare y HEPA.

**Architecture:** la regla vive en `src/core/ronda.ts` y se apoya en el evento `RONDA_EQUIPOS`, con una marca nueva `completa`. Una
pantalla nueva, `RevisionEquipos`, se muestra en lugar del control y dentro de la Ronda nocturna. No cambia el servidor.

**Tech Stack:** React, TypeScript, Dexie, Vitest, Playwright. Sin dependencias nuevas.

**Spec:** `docs/prd/PRD_EQUIPOS_TURNO_NOCHE.md`

## Global Constraints

- Turno noche: 20:00 a 08:00, con `turnoDe` de `src/core/turnos.ts`. Manda el reloj, no la hora escrita en el control.
- Vida útil sin cambios: HME 2 días; TrachCare y HEPA 3 días.
- El HEPA de PB y AVEA (`POR_ESTADIA`) se muestra, pero no pide fecha.
- Eventos, PVE y el código de paro nunca se bloquean.
- Sin botón de «todo igual». Ninguna fecha se da por confirmada sola.
- Solo pacientes inventados en pruebas y capturas.
- Rama `feature/equipos-turno-noche`. PR en borrador hacia `develop`. No se integra sin el acuerdo de Diego (P02).

## Review Focus

1. Los eventos aún se están leyendo: no debe pedirse una revisión ya hecha (Tarea 3).
2. Dan las 20:00 con un control a medio escribir: aparece la revisión y el borrador sigue (Tarea 3).
3. Sala sin ventilador anotado: hay una respuesta que deja seguir (Tarea 2).
4. Ronda de un toque hecha antes o después de la completa: ni la reemplaza ni la anula (Tarea 1).
5. Doble toque en «Continuar al control»: se guarda una sola revisión (Tarea 2).

## Archivos

| Archivo | Cambio |
|---|---|
| `src/core/tipos.ts` | `completa?: true` en `RONDA_EQUIPOS` |
| `src/core/ronda.ts` | Regla, elementos por pedir y armado de la revisión |
| `src/core/ronda.test.ts` | Pruebas de la regla |
| `src/celular/RevisionEquipos.tsx` | Nuevo: la pantalla y su guardado |
| `src/celular/RondaCel.tsx` | De noche usa `RevisionEquipos`; corrige el tope de fecha |
| `src/celular/Celular.tsx` | Muestra la revisión antes del control |
| `e2e/zona.cjs` | Nuevo: fija la hora local de las pruebas de pantalla |
| `e2e/revision-noche.cjs` | Nuevo: recorrido nocturno |
| `e2e/flujo.cjs`, `package.json` | El recorrido actual corre siempre de día; se suma el nuevo |

---

### Task 1: La regla

**Files:** Modify `src/core/tipos.ts`, `src/core/ronda.ts` · Test `src/core/ronda.test.ts`

**Interfaces — Produces:**

```ts
export type RespuestaFiltro = { readonly tipo: "COINCIDE" } | { readonly tipo: "FECHA"; readonly fecha: string } | { readonly tipo: "NO_SE_VE" };
export type RespuestasFiltros = Partial<Record<ElementoCircuito, RespuestaFiltro>>;
export function revisionCompletaDelTurno(eventos: readonly EventoClinico[], ahora: Date): Ronda | null;
export function exigeRevision(eventos: readonly EventoClinico[], ahora: Date): boolean;
export function filtrosPorRevisar(eventos: readonly EventoClinico[], ahora: Date, ctx: ContextoFiltros): readonly VigenciaFiltro[];
/** Texto de lo que falta o está mal en una respuesta, o null si sirve. */
export function problemaRespuesta(v: VigenciaFiltro, r: RespuestaFiltro | undefined, ahora: Date): string | null;
/** Fechas que cambian respecto de lo anotado. COINCIDE y NO_SE_VE no generan cambio. */
export function fechasCorregidas(vig: readonly VigenciaFiltro[], r: RespuestasFiltros): readonly { readonly elemento: ElementoCircuito; readonly fecha: string }[];
/** Un hallazgo por cada NO_SE_VE. */
export function hallazgosNoSeVe(r: RespuestasFiltros): readonly HallazgoRonda[];
```

- [ ] **Step 1: preparar.** `npm ci && npm run check`. Esperado: todo en verde antes de tocar nada. Si no, detenerse e informar.
- [ ] **Step 2: escribir las pruebas** en `ronda.test.ts`, usando sus ayudas `en` y `ev`:

```ts
describe("revisión obligatoria de la noche", () => {
  const noche = new Date(2026, 10, 23, 21, 0);
  const completa = (cuando: string) => ev("RONDA_EQUIPOS", cuando, { hallazgos: [], completa: true });
  const ctx = (over: object = {}) => ({ ep: { viaAereaActual: "TET", equipos: [], ingresadoEn: en(20, 10), ...over } }) as never;
  const elementos = (c: never) => filtrosPorRevisar([], noche, c).map((v) => v.elemento);
  const servo = { tipo: "VENTILADOR", modelo: "Servo U", enUso: true };

  it("se exige de 20:00 a 07:59 y no de día", () => {
    expect([[23, 19], [23, 20], [24, 7], [24, 8]].map(([d, h]) => exigeRevision([], new Date(2026, 10, d!, h!)))).toEqual([false, true, true, false]);
  });
  it("vale toda la noche, también pasada la medianoche, y no la noche siguiente", () => {
    const e = [completa(en(23, 21))];
    expect(exigeRevision(e, new Date(2026, 10, 24, 2))).toBe(false);
    expect(exigeRevision(e, new Date(2026, 10, 24, 21))).toBe(true);
  });
  it("la ronda de un toque no cuenta, ni anula una completa", () => {
    const rapida = (h: number) => ev("RONDA_EQUIPOS", en(23, h), { hallazgos: [] });
    expect(exigeRevision([rapida(20)], noche)).toBe(true);
    expect(exigeRevision([completa(en(23, 20)), rapida(21)], new Date(2026, 10, 23, 22))).toBe(false);
  });
  it("pide solo los filtros que corresponden", () => {
    expect(elementos(ctx({ viaAereaActual: "NATURAL" }))).toEqual([]);
    expect(elementos(ctx()).slice().sort()).toEqual(["HME", "TRACHCARE"]);
    expect(elementos(ctx({ equipos: [servo] })).slice().sort()).toEqual(["HEPA", "HME", "TRACHCARE"]);
    expect(elementos(ctx({ equipos: [{ ...servo, modelo: "PB 840" }] }))).not.toContain("HEPA");
  });
  it("exige respuesta y no acepta una fecha futura; a las 20:30 acepta la del día siguiente", () => {
    const v = filtrosPorRevisar([], noche, ctx())[0]!;
    const a = new Date(2026, 10, 23, 20, 30);
    expect(problemaRespuesta(v, undefined, a)).not.toBeNull();
    expect(problemaRespuesta(v, { tipo: "FECHA", fecha: "" }, a)).not.toBeNull();
    expect(problemaRespuesta(v, { tipo: "FECHA", fecha: "2026-11-24" }, a)).toBeNull();
    expect(problemaRespuesta(v, { tipo: "FECHA", fecha: "2026-11-25" }, a)).not.toBeNull();
    expect(problemaRespuesta({ ...v, cambiadoEn: null }, { tipo: "COINCIDE" }, a)).not.toBeNull();
    expect(problemaRespuesta(v, { tipo: "NO_SE_VE" }, a)).toBeNull();
  });
  it("solo una fecha distinta genera cambio; «No se ve» deja un hallazgo", () => {
    const vig = [{ elemento: "HME", cambiadoEn: "2026-11-22" }, { elemento: "TRACHCARE", cambiadoEn: "2026-11-22" }] as never;
    expect(fechasCorregidas(vig, { HME: { tipo: "FECHA", fecha: "2026-11-23" }, TRACHCARE: { tipo: "FECHA", fecha: "2026-11-22" } }))
      .toEqual([{ elemento: "HME", fecha: "2026-11-23" }]);
    expect(hallazgosNoSeVe({ HME: { tipo: "NO_SE_VE" }, TRACHCARE: { tipo: "COINCIDE" } }))
      .toEqual([{ elemento: "HME", texto: "Filtro HME: no se ve la fecha, revisar o cambiar" }]);
  });
});
```

- [ ] **Step 3: verlas fallar.** `npx vitest run src/core/ronda.test.ts`. Esperado: falla porque las funciones no existen.
- [ ] **Step 4: implementar** las firmas de arriba. `revisionCompletaDelTurno` busca **cualquier** ronda completa del turno, no la última.
  `rondaDelTurno` no cambia. El tope de fecha es `fechaEtiquetaAhora(ahora)`.
- [ ] **Step 5: verlas pasar** con el mismo comando y luego `npm run check`.
- [ ] **Step 6: commit** `Revisión nocturna de equipos: la regla`.

### Task 2: La pantalla, también dentro de la Ronda

**Files:** Create `src/celular/RevisionEquipos.tsx`, `e2e/zona.cjs`, `e2e/revision-noche.cjs` · Modify `src/celular/RondaCel.tsx`, `package.json`

**Interfaces**
- Consumes: todo lo de la Tarea 1; `PanelEquipos` de `TabControl.tsx`; `baseEvento` de `eventos-ui.ts`.
- Produces:

```ts
export function RevisionEquipos(p: { r: ResumenCama; ahora: Date; rutAutor: string; textoBoton: string; conOtro?: boolean; onLista: () => void }): JSX.Element;
```
```js
// e2e/zona.cjs: nombre de zona "Etc/GMT±N" en que ahora son las `hora` en punto y minutos. Etc/GMT+3 es UTC-3.
module.exports = { zonaConHora(hora) {} };
```

Decisiones de la pantalla:
- No usa portal: quien la llama decide dónde va.
- **Ventilador:** «Coincide» y «Cambiar» (abre `PanelEquipos`). Si `ep.equipos` no trae un `VENTILADOR`, el primer botón dice «Sin ventilador en sala».
  Cambiar los equipos borra la respuesta: hay que confirmar la sala nueva.
- **Cada filtro:** «Coincide», «Otra fecha» y «No se ve». Sin fecha anotada no aparece «Coincide» y «Otra fecha» dice «Escribir fecha».
- Los botones son `button` con `aria-pressed`, dentro de un `role="group"` con `aria-label` igual al nombre del elemento.
- El botón final está deshabilitado mientras falte una respuesta o `problemaRespuesta` devuelva texto; ese texto se muestra.
- `conOtro` agrega «Otro hallazgo (opcional)», como hoy en la Ronda.
- **Al guardar:** primero los cambios de filtro, con hora un segundo anterior, y después `RONDA_EQUIPOS` con `completa: true`, igual que `RondaCama`.
  Hallazgos: los de `hallazgosNoSeVe`, más `hallazgosSugeridos` ya corregidos, sin repetir elemento, más el escrito a mano.
- Un `useRef` impide guardar dos veces. Si falla, se avisa con `avisar`, no se llama a `onLista` y las respuestas siguen en pantalla.

- [ ] **Step 1: `e2e/zona.cjs`** y su comprobación:
  `node -e 'process.env.TZ=require("./e2e/zona.cjs").zonaConHora(21);console.log(new Date().getHours())'` → `21`.
- [ ] **Step 2: escribir `e2e/revision-noche.cjs`** con el arranque de `flujo.cjs` (vite preview, ingreso de demostración) y `process.env.TZ = zonaConHora(21)`
  antes de abrir el navegador. Casos de esta tarea, desde la Ronda nocturna de Cama 2:
  1. el botón final parte deshabilitado y se activa solo al responder todo;
  2. «Otra fecha» con la fecha de hace 4 días deja «Filtro HME vencido» en la campana;
  3. dos toques seguidos al botón final dejan **un** `RONDA_EQUIPOS` con `completa: true` en IndexedDB;
  4. en una cama sin ventilador anotado aparece «Sin ventilador en sala» y permite terminar.
- [ ] **Step 3: verlo fallar.** `npm run build && node e2e/revision-noche.cjs`. Esperado: falla el caso 1.
- [ ] **Step 4: implementar `RevisionEquipos`** y usarla en `RondaCama` cuando `turnoDe(ahora).tipo === "NOCHE"`, con `conOtro`. De día, `RondaCama` queda igual.
- [ ] **Step 5: corregir el tope de fecha** de `RondaCama`: `max={fechaEtiquetaAhora(ahora)}` en lugar de la fecha UTC.
- [ ] **Step 6: verlo pasar** con el comando del paso 3. Agregar `revision-noche.cjs` al script `e2e` de `package.json`. `npm run check` en verde.
- [ ] **Step 7: commit** `Revisión nocturna de equipos: pantalla y Ronda`.

### Task 3: Exigirla antes del control

**Files:** Modify `src/celular/Celular.tsx`, `e2e/flujo.cjs`, `e2e/revision-noche.cjs`

**Interfaces — Consumes:** `exigeRevision` (Tarea 1), `RevisionEquipos` (Tarea 2).

- [ ] **Step 1: agregar los casos** a `revision-noche.cjs`:
  1. abrir el control de Cama 2 muestra «Revisión de equipos» y no existe `#btn-guardar-control`;
  2. con la revisión pendiente, Eventos y el código de paro abren;
  3. con la revisión pendiente, la PVE abre;
  4. al completarla aparece el control; tras guardarlo, el segundo control no la pide;
  5. confirmar la cama con el atajo de un toque de la Ronda no evita la revisión;
  6. con vía aérea natural solo se pide el ventilador;
  7. «No se ve» deja entrar y el hallazgo aparece en la campana;
  8. tras recargar la página con la revisión hecha, nunca aparece «Revisión de equipos» (observar con `MutationObserver` desde `addInitScript`);
  9. con `clock.install` a las 19:59 y FC escrita, avanzar a las 20:01 muestra la revisión; al completarla, la FC sigue ahí.
- [ ] **Step 2: verlos fallar.** `npm run build && node e2e/revision-noche.cjs`. Esperado: falla el caso 1.
- [ ] **Step 3: distinguir «leyendo» de «sin eventos».** La consulta de `eventos` parte en `null`; el resto del componente recibe una lista vacía constante mientras tanto.
- [ ] **Step 4: poner la revisión** justo antes del `return` final, el de la pantalla «Control», después de las ramas de eventos, PVE y evaluaciones. Si los eventos se están leyendo y es de noche, mostrar «Cargando…».
  Si `exigeRevision(eventos, ahora)`, mostrar `cabecera`, el título «Revisión de equipos» y `RevisionEquipos` con «Continuar al control».
  No llamar a `descartar`: el borrador vive en el store y debe seguir. Cerrar el teclado propio al aparecer.
- [ ] **Step 5: cerrar el hueco del reloj.** La pantalla se refresca cada 30 s: al inicio de `guardarUnaVez`, si `exigeRevision(eventos, new Date())`,
  avisar «Antes del control, revisa los equipos de la sala.» y volver sin guardar.
- [ ] **Step 6: fijar de día el recorrido actual.** En `flujo.cjs`, `process.env.TZ = zonaConHora(12)` al inicio, solo cuando `E2E_SERVIDOR` no es `django`.
- [ ] **Step 7: verlos pasar.** `npm run check`, `npm run build`, `npm run e2e` y `npm run e2e:django`. Repetir `npm run e2e` con el Chrome instalado mediante `PLAYWRIGHT_CHROMIUM_PATH`.
  Si `e2e:django` abre un control y falla solo de noche, darle ahí una hora diurna coherente con la zona del servidor; no apagar la regla.
- [ ] **Step 8: commit** `Revisión nocturna de equipos: obligatoria antes del control`.

### Task 4: Comprobar el viaje y abrir el PR

**Files:** Modify `servidor/movil/pruebas/test_registros.py`, `docs/prd/PRD_EQUIPOS_TURNO_NOCHE.md` si algo cambió

- [ ] **Step 1: prueba del servidor** `test_la_ronda_completa_vuelve_a_los_demas_telefonos`: guardar un `RONDA_EQUIPOS` con `completa: true` como un usuario, leer como otro y
  comprobar `evento["completa"] is True`. Se espera que pase sin tocar el servidor. Si falla, detenerse e informar: el PRD dice que el servidor no cambia.
- [ ] **Step 2:** `cd servidor && .venv/bin/pytest -q`. Esperado: verde y sin omitidas nuevas.
- [ ] **Step 3: revisión independiente** por un agente que no programó, contra el PRD. Foco: que ningún camino guarde un control nocturno sin revisión, salvo el post extubación de la PVE, y que nada bloquee Eventos, PVE ni el paro.
- [ ] **Step 4: PR en borrador** hacia `develop` con el checklist de la sección 8 del PRD, corrido y marcado uno por uno con evidencia.
  Bajo `## Solo en dispositivo real`: elegir la fecha del día siguiente a las 20:30 en un iPhone y en un Android.
- [ ] **Step 5: detenerse.** Se integra solo con el acuerdo de Diego (P02), pruebas en verde y el visto bueno de Manuel.
