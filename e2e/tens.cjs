/**
 * Prueba de punta a punta de Kaptus TENS en un navegador real (PRD §8 y «Foco de revisión» del plan).
 *
 *   npm run build && npm run build:tens && NODE_PATH=$(npm root -g) npm run e2e:tens
 *
 * Levanta el servidor de ensayo (scripts/tens-servidor-ensayo.cjs, mismo Logica.gs del servicio) en un
 * puerto libre y `vite preview` sobre `dist` (con los service worker de producción). Abre dos teléfonos
 * (Chromium 390x844) con dos TENS distintos y recorre cada punto, imprimiendo OK / FALLA / NO VERIFICADO.
 * Sale con código ≠ 0 si algún punto falla. Capturas en e2e/capturas-tens/ (ignorada por git).
 *
 * Hora: el servidor (/_ensayo/reloj) y los teléfonos (clock de Playwright) se fijan juntos en una línea
 * de tiempo ficticia que solo avanza (10 y 11-dic-2026, hora de Chile). Datos 100 % ficticios.
 * Variables opcionales: PLAYWRIGHT_CHROMIUM_PATH apunta a un Chromium ya instalado; E2E_TENS_SERVIDOR=django usa
 * el servidor Django (servidor/.venv, `manage.py tens_ensayo`) en vez del de Node.
 */
const { spawn } = require("node:child_process");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const net = require("node:net");
const path = require("node:path");
const { chromium } = require("playwright");

const RAIZ = path.join(__dirname, "..");
const CAPTURAS = path.join(__dirname, "capturas-tens");
const ZONA = "America/Santiago";
const MOVIL = { viewport: { width: 390, height: 844 }, timezoneId: ZONA, locale: "es-CL", hasTouch: true };

// Datos ficticios que el censo de ensayo trae y que NUNCA deben llegar al teléfono (PRD NO4).
const NOMBRE_FICTICIO = "Rosa Ficticia Prueba";
const RUT_FICTICIO = "11.111.111-1";

// ── Resultados ───────────────────────────────────────────────────────────────
const resultados = [];
class NoVerificado extends Error {}
/** Páginas que se fotografían cuando un punto falla (para ver qué había en pantalla). */
const paginasAFotografiar = [];
async function punto(id, frase, fn) {
  try {
    await fn();
    resultados.push({ id, estado: "OK", frase });
    console.log(`  OK             ${id} · ${frase}`);
  } catch (e) {
    if (e instanceof NoVerificado) {
      resultados.push({ id, estado: "NO VERIFICADO", frase, detalle: e.message });
      console.log(`  NO VERIFICADO  ${id} · ${frase}\n                 motivo: ${e.message}`);
    } else {
      resultados.push({ id, estado: "FALLA", frase, detalle: e.message });
      for (const [i, pg] of paginasAFotografiar.entries()) {
        await pg.screenshot({ path: path.join(CAPTURAS, `falla-${id.replace(/[^\w.-]/g, "_")}-${i}.png`) }).catch(() => undefined);
      }
      console.log(`  FALLA          ${id} · ${frase}\n                 ${String(e.message).split("\n").slice(0, 8).join("\n                 ")}`);
    }
  }
}

// ── Utilidades ───────────────────────────────────────────────────────────────
const dormir = (ms) => new Promise((r) => setTimeout(r, ms));
async function esperar(fn, ms = 10_000, cada = 150) {
  const fin = Date.now() + ms;
  let ultimo;
  for (;;) {
    try {
      const v = await fn();
      if (v !== false && v !== undefined && v !== null) return v;
      ultimo = new Error("la condición no se cumplió");
    } catch (e) {
      ultimo = e;
    }
    if (Date.now() > fin) throw ultimo;
    await dormir(cada);
  }
}

function puertoLibre() {
  return new Promise((resolve, reject) => {
    const s = net.createServer();
    s.unref();
    s.on("error", reject);
    s.listen(0, "127.0.0.1", () => {
      const { port } = s.address();
      s.close(() => resolve(port));
    });
  });
}

/** Hora local de Chile (diciembre = UTC-3). */
const H = (dia, hh, mm = 0) =>
  new Date(`2026-12-${String(dia).padStart(2, "0")}T${String(hh).padStart(2, "0")}:${String(mm).padStart(2, "0")}:00-03:00`);
const hhmmCl = (iso) =>
  new Date(iso).toLocaleTimeString("es-CL", { timeZone: ZONA, hour: "2-digit", minute: "2-digit", hour12: false });

(async () => {
  const PUERTO_SRV = Number(process.env.E2E_TENS_SRV) || (await puertoLibre());
  const PUERTO_WEB = Number(process.env.E2E_TENS_WEB) || (await puertoLibre());
  const SRV = `http://127.0.0.1:${PUERTO_SRV}`;
  const EXEC = `${SRV}/exec`;
  const WEB = `http://localhost:${PUERTO_WEB}/`;
  const TENS = `${WEB}tens/`;
  const ENLACE = `${TENS}#config?u=${encodeURIComponent(EXEC)}&a=ensayo`;

  fs.mkdirSync(CAPTURAS, { recursive: true });
  for (const f of ["dist/index.html", "dist/tens/index.html", "dist/tens/sw.js"]) {
    if (!fs.existsSync(path.join(RAIZ, f))) {
      console.error(`Falta ${f}: corre antes «npm run build && npm run build:tens».`);
      process.exit(1);
    }
  }

  // E2E_TENS_SERVIDOR=django levanta el servidor Django de ensayo en vez del de Node (mismo contrato).
  const conDjango = process.env.E2E_TENS_SERVIDOR === "django";
  const entornoSrv = { ...process.env, PUERTO: String(PUERTO_SRV), HOST: "127.0.0.1", TZ: ZONA, RELOJ_INICIAL: H(10, 7, 40).toISOString() };
  const pythonDjango = path.join(RAIZ, "servidor", ".venv", "bin", "python");
  if (conDjango && !fs.existsSync(pythonDjango)) {
    console.error("Falta servidor/.venv: crea el entorno antes (cd servidor && python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt).");
    process.exit(1);
  }
  const servidor = conDjango
    ? spawn(pythonDjango, [path.join(RAIZ, "servidor", "manage.py"), "tens_ensayo"], {
        cwd: path.join(RAIZ, "servidor"),
        env: entornoSrv,
        stdio: ["ignore", "ignore", "inherit"]
      })
    : spawn(process.execPath, [path.join(RAIZ, "scripts", "tens-servidor-ensayo.cjs")], {
        env: entornoSrv,
        stdio: ["ignore", "ignore", "inherit"]
      });
  const vista = spawn("npx", ["vite", "preview", "--port", String(PUERTO_WEB), "--strictPort"], { cwd: RAIZ, stdio: "ignore" });

  const ctl = async (ruta, cuerpo) => {
    const r = await fetch(SRV + ruta, cuerpo === undefined ? {} : { method: "POST", body: JSON.stringify(cuerpo) });
    return r.json();
  };
  const registrosServidor = async () => (await ctl("/_ensayo/registros")).registros;

  let navegador;
  const errores = [];
  const respuestas = []; // {pagina, peticion, cuerpo}
  const contextosConReloj = [];

  let censoApagado = false;
  /** Con `false` el servidor de ensayo además refresca el censo a su hora actual. */
  async function apagarCenso(apagado) {
    censoApagado = apagado;
    assert.equal((await ctl("/_ensayo/apagar-censo", { apagado })).ok, true);
  }

  /** Fija la hora del servidor y la de todos los teléfonos a la vez (coherentes, R25). */
  async function fijarHora(fecha, { salvo = [] } = {}) {
    const r = await ctl("/_ensayo/reloj", { iso: fecha.toISOString() });
    assert.equal(r.ok, true, "el servidor de ensayo no aceptó la hora");
    // En producción el censo se refresca cada minuto; aquí la hora salta. Sin refrescarlo, Django deja «a revisar» (y
    // fuera de los totales) todo control posterior al último censo.
    if (!censoApagado) await apagarCenso(false);
    for (const c of contextosConReloj) if (!salvo.includes(c)) await c.clock.setSystemTime(fecha);
  }

  try {
    await esperar(async () => (await fetch(SRV + "/_ensayo/registros")).ok, 15_000, 200);
    await esperar(async () => (await fetch(TENS)).ok, 30_000, 250);
    navegador = await chromium.launch(process.env.PLAYWRIGHT_CHROMIUM_PATH ? { executablePath: process.env.PLAYWRIGHT_CHROMIUM_PATH } : {});

    // ── Censo inicial (con nombre y RUT ficticios que el servicio debe descartar) ──
    await fijarHora(H(10, 7, 40));
    let censo = [
      { pid: "pid-01", cama: 1, ingreso: H(7, 10).toISOString(), sexo: "F", edad: 67 },
      { pid: "pid-02", cama: 2, ingreso: H(8, 15).toISOString(), sexo: "M", edad: 54 },
      { pid: "pid-03", cama: 3, ingreso: H(5, 9).toISOString(), sexo: "M", edad: 71 },
      { pid: "pid-04", cama: 4, ingreso: H(9, 22).toISOString(), sexo: "F", edad: 38 },
      { pid: "pid-05", cama: 5, ingreso: H(3, 11).toISOString(), sexo: "F", edad: 82 },
      { pid: "pid-06", cama: 6, ingreso: H(10, 3).toISOString(), sexo: "M", edad: 45 }
    ];
    const conIdentidad = (filas) => filas.map((f) => ({ ...f, nombre: NOMBRE_FICTICIO, rut: RUT_FICTICIO }));
    const ponerCenso = async (filas) => {
      const r = await ctl("/_ensayo/censo", { filas: conIdentidad(filas) });
      assert.equal(r.ok, true, "el censo de ensayo no se aceptó: " + JSON.stringify(r));
    };
    await ponerCenso(censo);

    // ── Teléfonos ─────────────────────────────────────────────────────────────
    const vigilar = (p, nombre) => {
      p.on("pageerror", (e) => errores.push(`${nombre} pageerror: ${e.message}`));
      p.on("response", async (r) => {
        if (!r.url().startsWith(SRV)) return;
        try {
          respuestas.push({ pagina: nombre, peticion: r.request().postData() ?? "", cuerpo: await r.text() });
        } catch {
          // respuesta ya descartada
        }
      });
    };
    // Teléfonos principales sin service worker para poder interceptar la red (Foco 3); el service
    // worker se prueba aparte (C-sw y §8.10). El reloj del teléfono parte en la hora fijada al servidor.
    async function telefono(nombre, correo, opciones = {}) {
      const ctx = await navegador.newContext({ ...MOVIL, serviceWorkers: "block", ...opciones });
      await ctx.clock.install({ time: horaFijada });
      contextosConReloj.push(ctx);
      const pg = await ctx.newPage();
      vigilar(pg, nombre);
      await pg.goto(ENLACE);
      await entrar(pg, correo);
      return { ctx, pg };
    }
    let horaFijada = H(10, 7, 40);
    const fijar = async (f, o) => {
      horaFijada = f;
      await fijarHora(f, o);
    };

    async function entrar(pg, correo, pin = "1234") {
      await pg.waitForSelector("#correo");
      await pg.fill("#correo", correo);
      await pg.fill("#pin", pin);
      await pg.click("button[type=submit]");
      await pg.waitForSelector(".t-barra", { timeout: 15_000 });
      // Tras reingresar la app vuelve a la pantalla en que estaba (camas o un paciente).
      await esperar(async () => (await pg.locator(".t-cama, h2").count()) >= 1, 15_000);
    }

    const camaLoc = (pg, n) => pg.locator(".t-cama").filter({ has: pg.locator(".t-cama-n", { hasText: new RegExp(`^CAMA\\s*${n}$`) }) });
    async function aCamas(pg) {
      for (let i = 0; i < 5 && (await pg.locator(".t-volver").count()); i++) {
        await pg.locator(".t-volver").first().click();
        await dormir(150);
      }
      await pg.waitForSelector(".t-camas");
    }
    async function abrirCama(pg, n) {
      await aCamas(pg);
      await camaLoc(pg, n).first().click();
      await pg.waitForSelector(`h2:has-text("Cama")`);
      await esperar(async () => (await pg.locator("h2").first().textContent()).replace(/\s/g, "") === `Cama${n}`);
    }
    /** Captura de página completa desde arriba (si no, la barra fija queda a media página). */
    const fotoPagina = async (pg, nombre) => {
      await pg.evaluate(() => window.scrollTo(0, 0));
      await dormir(100);
      // En página completa el pie fijo se dibujaría encima del contenido: se pone al final.
      await pg.screenshot({ path: path.join(CAPTURAS, nombre), fullPage: true, style: ".t-pie{position:static!important}" });
    };
    /** Captura de un elemento sin el pie fijo de botones encima. */
    const fotoElemento = (loc, nombre) => loc.screenshot({ path: path.join(CAPTURAS, nombre), style: ".t-pie{display:none!important}" });
    const leerNumero = (t) => Number(String(t).replace(/[^\d]/g, ""));
    const totalYa = async (pg, titulo) => leerNumero(await pg.textContent(`section[aria-label="Pérdidas ${titulo}"] .t-total-ml`));
    /** El total que muestra la pantalla; si se pasa `esperado`, espera hasta 5 s a que la pantalla se ponga al día. */
    const total = async (pg, titulo, esperado) => {
      if (esperado === undefined) return totalYa(pg, titulo);
      try {
        await esperar(async () => (await totalYa(pg, titulo)) === esperado, 5_000);
      } catch {}
      return totalYa(pg, titulo);
    };
    const respuestasSync = (nombre) => respuestas.filter((r) => r.pagina === nombre && r.peticion.includes('"sincronizar"'));

    async function sincronizar(pg, nombre) {
      const antes = respuestasSync(nombre).length;
      await pg.click(".t-sync");
      await esperar(() => respuestasSync(nombre).length > antes, 10_000);
      await dormir(500);
    }
    async function teclear(pg, valor) {
      for (const k of String(valor)) await pg.click(`.t-teclado button:text-is("${k}")`);
    }
    /** Abre la pantalla Anotar desde la ficha: Temperatura y Diuresis por su enlace «Otra hora»; el resto por «Otras pérdidas». */
    async function abrirAnotar(pg, tipo, clase) {
      if (tipo === "T") await pg.click('section.t-casilla[aria-label="Temperatura °C"] .t-enlace');
      else if (clase === "Diuresis") await pg.click('section.t-casilla[aria-label="Diuresis mL"] .t-enlace');
      else {
        await pg.click('.t-pie button:has-text("Otras pérdidas")');
        await pg.click(`.t-hoja .t-fila:has-text("${clase}")`);
      }
      await pg.waitForSelector(".t-teclado, #nomedida");
      assert.equal(await pg.locator(".t-clases").count(), 0, "la clase ya viene elegida: no debe verse el selector");
    }
    /** Anota en una casilla directa de la ficha («Temperatura °C» o «Diuresis mL») con la hora de ahora. */
    async function anotarCasilla(pg, titulo, valor) {
      const sec = pg.locator(`section.t-casilla[aria-label="${titulo}"]`);
      await sec.locator("input").fill(String(valor));
      await sec.locator('button:has-text("Guardar")').click();
      await esperar(async () => (await sec.locator("[role=status], [role=alert], [role=group]").count()) > 0, 5_000);
      return sec;
    }
    /**
     * Anota desde la pantalla Paciente. `dialogo`: null = no debe aparecer; "confirmar" = aparece y se acepta;
     * "cancelar" = aparece y se cierra sin guardar. Devuelve el texto del diálogo, si lo hubo.
     */
    async function anotar(pg, { tipo, clase, ml, sinMedir, temp, hora, dialogo = null, captura }) {
      await abrirAnotar(pg, tipo, clase);
      if (tipo === "P") {
        if (sinMedir) {
          await pg.click('.t-conmutador button:has-text("Sin medir")');
          await pg.click(`.t-rapidas button:text-is("${sinMedir}")`);
        } else await teclear(pg, ml);
      } else await teclear(pg, temp);
      if (hora) await pg.fill("#hora", hora);
      if (captura) await pg.screenshot({ path: path.join(CAPTURAS, captura) });
      await pg.click('.t-pie button:has-text("Guardar")');
      let texto = null;
      if (dialogo) {
        await pg.waitForSelector(".t-velo[role=dialog]");
        texto = await pg.textContent(".t-velo[role=dialog]");
        if (dialogo === "confirmar") await pg.click(".t-velo .t-btn.prim");
        else {
          await pg.click('.t-velo button:text-is("Revisar")');
          await pg.click('.t-volver:has-text("Cancelar")');
        }
      } else {
        await dormir(250);
        if (await pg.locator(".t-velo[role=dialog]").count()) throw new Error("apareció un diálogo inesperado: " + (await pg.textContent(".t-velo")));
        const alerta = pg.locator(".t-aviso.crit[role=alert]");
        if (await alerta.count()) throw new Error("la app no guardó: " + (await alerta.textContent()));
      }
      await pg.waitForSelector('section[aria-label="Pérdidas Turno"]');
      return texto;
    }
    const item = (pg, valor) => pg.locator(".t-item").filter({ has: pg.locator(".t-item-valor", { hasText: new RegExp(`^${valor}$`) }) });
    async function corregir(pg, valorViejo, nuevo, { tipo = "P" } = {}) {
      await item(pg, valorViejo).filter({ has: pg.locator('button:has-text("Corregir")') }).first().locator('button:has-text("Corregir")').click();
      await pg.waitForSelector(".t-teclado");
      for (let i = 0; i < 6; i++) await pg.click('.t-teclado button[aria-label="Borrar"]');
      await teclear(pg, nuevo);
      await pg.click('.t-pie button:has-text("Guardar corrección")');
      await dormir(250);
      if (await pg.locator(".t-velo[role=dialog]").count()) await pg.click(".t-velo .t-btn.prim");
      await pg.waitForSelector('section[aria-label="Pérdidas Turno"]');
      void tipo;
    }
    async function anular(pg, valor, motivo) {
      await item(pg, valor).filter({ has: pg.locator('button:has-text("Anular")') }).first().locator('button:has-text("Anular")').click();
      await pg.fill("#motivo", motivo);
      await pg.click('.t-velo button:text-is("Anular")');
      await pg.waitForSelector(".t-velo", { state: "detached" });
    }
    const volcarIDB = (pg) =>
      pg.evaluate(
        () =>
          new Promise((res, rej) => {
            const r = indexedDB.open("kaptus-tens");
            r.onerror = () => rej(r.error);
            r.onsuccess = () => {
              const db = r.result;
              const nombres = [...db.objectStoreNames];
              const out = {};
              if (!nombres.length) return res(out);
              const tx = db.transaction(nombres, "readonly");
              let n = nombres.length;
              for (const s of nombres) {
                const q = tx.objectStore(s).getAll();
                q.onsuccess = () => {
                  out[s] = q.result;
                  if (--n === 0) {
                    db.close();
                    res(out);
                  }
                };
              }
            };
          })
      );
    const colaPendiente = async (pg) => ((await volcarIDB(pg)).cola ?? []).filter((e) => e.estado === "pendiente").length;

    console.log(`Kaptus TENS · servidor de ensayo ${SRV} · app ${TENS}\n`);
    const A = await telefono("A", "tens1@ensayo.cl");
    const B = await telefono("B", "tens2@ensayo.cl");
    const a = A.pg;
    const b = B.pg;
    paginasAFotografiar.push(a, b);

    // ── PRD §8.3 + Foco 1: turnos ─────────────────────────────────────────────
    await fijar(H(10, 7, 45));
    let noche = {};
    await punto("§8.3a", "a las 07:45 un registro de las 03:00 cuenta en el turno noche que empezó el día anterior", async () => {
      await sincronizar(a, "A");
      await abrirCama(a, 2);
      await anotar(a, { tipo: "P", clase: "Diuresis", ml: 100, hora: "03:00" });
      assert.match(await a.textContent(".t-turno"), /Turno noche\s*20:00–08:00/);
      assert.equal(await total(a, "Turno", 100), 100, "turno noche");
      assert.equal(await total(a, "24 horas", 100), 100, "día de balance que empezó ayer a las 08:00");
      await a.click('button:has-text("Resumen")');
      await a.waitForSelector('section[aria-label="Turno anterior"]');
      const actual = await a.textContent('section[aria-label="Turno actual"]');
      assert.match(actual, /Turno noche 09-12/, "el turno en curso empezó el día anterior");
      assert.match(actual, /03:00\s*100 mL/, "la diuresis de las 03:00 está en el turno en curso");
      assert.match(await a.textContent('section[aria-label="Turno anterior"]'), /Turno día 09-12/);
      await a.click(".t-volver");
      const reg = (await registrosServidor()).find((r) => r.pid === "pid-02" && r.ml === 100);
      assert.ok(reg, "el servidor no tiene el registro");
      assert.equal(hhmmCl(reg.horaControl), "03:00");
      noche = { ml: 100 };
    });

    await fijar(H(10, 8, 10));
    let dialogo0750 = "";
    await punto("§8.3b", "07:50 y 08:10 caen en turnos distintos (noche y día)", async () => {
      await sincronizar(a, "A");
      await abrirCama(a, 2);
      dialogo0750 = await anotar(a, { tipo: "P", clase: "Diuresis", ml: 200, hora: "07:50", dialogo: "confirmar" });
      await anotar(a, { tipo: "P", clase: "Diuresis", ml: 300 });
      assert.match(await a.textContent(".t-turno"), /Turno día\s*08:00–20:00/);
      assert.equal(await total(a, "Turno", 300), 300, "turno día: solo el de las 08:10");
      assert.equal(await total(a, "24 horas", 300), 300, "día de balance de hoy: solo el de las 08:10");
      assert.equal(await total(a, "Desde el ingreso", 600), 600, "desde el ingreso: 100 + 200 + 300");
      void noche;
    });
    await punto("Foco 1", "registro con hora 07:50 guardado a las 08:10: pide confirmar y no cuenta en el turno día", async () => {
      assert.match(dialogo0750 ?? "", /turno/i, "la app no pidió confirmar la hora anterior al turno");
      const regs = await registrosServidor();
      const r = regs.find((x) => x.pid === "pid-02" && x.ml === 200);
      assert.ok(r, "no llegó al servidor");
      assert.equal(hhmmCl(r.horaControl), "07:50", "el servidor guardó la hora del control, no la de guardado");
      assert.equal(await total(a, "Turno", 300), 300);
    });

    // ── PRD §8.1: dos teléfonos, mismo total ──────────────────────────────────
    await fijar(H(10, 8, 20));
    await punto("§8.1", "dos teléfonos anotan en la misma cama y muestran el mismo total tras sincronizar", async () => {
      await abrirCama(a, 1);
      await anotar(a, { tipo: "P", clase: "Diuresis", ml: 250 });
      await sincronizar(b, "B");
      await abrirCama(b, 1);
      await anotar(b, { tipo: "P", clase: "Drenaje", ml: 150 });
      await sincronizar(b, "B");
      await sincronizar(a, "A");
      assert.equal(await total(a, "Turno", 400), 400, "teléfono A");
      assert.equal(await total(b, "Turno", 400), 400, "teléfono B");
      await aCamas(a);
      await aCamas(b);
      const enLista = async (pg) => leerNumero(await camaLoc(pg, 1).locator(".t-dato").nth(1).locator("b").textContent());
      assert.equal(await enLista(a), 400);
      assert.equal(await enLista(b), 400);
    });

    // ── R24: doble anotación ──────────────────────────────────────────────────
    await fijar(H(10, 8, 25));
    await punto("C-R24", "aviso de doble anotación: B intenta otra diuresis en cama 1 y ve la de tens1 de hace 5 min", async () => {
      await sincronizar(b, "B");
      await abrirCama(b, 1);
      const t = await anotar(b, { tipo: "P", clase: "Diuresis", ml: 50, dialogo: "cancelar" });
      assert.match(t, /tens1 anotó Diuresis 250 mL a las 08:20/);
      assert.match(t, /¿Es otra pérdida\?/);
      assert.equal(await total(b, "Turno", 400), 400, "cancelar no guardó nada");
    });

    // ── PRD §8.2: sin señal ───────────────────────────────────────────────────
    await fijar(H(10, 8, 30));
    await punto("§8.2", "teléfono sin señal anota, recupera la señal y el registro aparece en el otro sin duplicarse", async () => {
      await B.ctx.setOffline(true);
      await abrirCama(b, 1);
      await anotar(b, { tipo: "T", temp: "37,8" });
      await esperar(async () => /por subir/.test(await b.textContent(".t-sync")));
      await sincronizar(a, "A");
      await abrirCama(a, 1);
      assert.equal(await item(a, "37,8 °C").count(), 0, "A no debía tenerlo aún");
      await B.ctx.setOffline(false);
      await sincronizar(b, "B");
      await esperar(async () => /Al día/.test(await b.textContent(".t-sync")));
      await sincronizar(a, "A");
      await esperar(async () => (await item(a, "37,8 °C").count()) === 1);
      await sincronizar(a, "A");
      assert.equal(await item(a, "37,8 °C").count(), 1, "duplicado en A");
      const enSrv = (await registrosServidor()).filter((r) => r.tempC === 37.8);
      assert.equal(enSrv.length, 1, "duplicado en el servidor");
      assert.equal(enSrv[0].autor, "tens2@ensayo.cl");
    });

    // ── Foco 3: corte tras llegar al servidor y reenvío ───────────────────────
    await fijar(H(10, 8, 35));
    await punto("Foco 3", "el lote llega al servidor pero la respuesta se corta: el reenvío no duplica y vuelve «aceptado»", async () => {
      let cortado = null;
      await a.route(EXEC, async (route) => {
        let cuerpo = {};
        try {
          cuerpo = JSON.parse(route.request().postData() || "{}");
        } catch {}
        if (!cortado && cuerpo.accion === "sincronizar" && Array.isArray(cuerpo.registros) && cuerpo.registros.length) {
          await route.fetch();
          cortado = cuerpo.registros.map((r) => r.id);
          await route.abort("connectionreset");
        } else await route.continue();
      });
      await abrirCama(a, 6);
      await anotar(a, { tipo: "P", clase: "Diuresis", ml: 80 });
      await esperar(() => cortado !== null);
      const id = cortado[0];
      assert.equal((await registrosServidor()).filter((r) => r.id === id).length, 1, "el primer envío sí llegó");
      await a.unroute(EXEC);
      // El sincronizador reintenta solo (espera creciente); también se toca «sincronizar».
      await esperar(async () => {
        if (!(await colaPendiente(a))) return true;
        await a.click(".t-sync").catch(() => undefined);
        return false;
      }, 20_000, 1000);
      const reenvio = respuestas.filter((r) => r.pagina === "A" && r.peticion.includes(id));
      assert.ok(reenvio.length >= 1, "no hubo reenvío visible");
      assert.ok(JSON.parse(reenvio[reenvio.length - 1].cuerpo).aceptados.includes(id), "el reenvío no dijo aceptado");
      assert.equal((await registrosServidor()).filter((r) => r.id === id).length, 1, "quedó duplicado en el servidor");
      await sincronizar(a, "A");
      assert.equal(await item(a, "Diuresis 80 mL").count(), 1);
      assert.equal(await total(a, "Turno", 80), 80);
    });

    // ── PRD §8.4: corrección y anulación ──────────────────────────────────────
    await fijar(H(10, 8, 40));
    await punto("§8.4", "una corrección cambia el total, una anulación lo descuenta y el historial muestra ambas con su autor", async () => {
      await sincronizar(a, "A");
      await abrirCama(a, 1);
      assert.equal(await total(a, "Turno", 400), 400);
      await corregir(a, "Diuresis 250 mL", "220");
      assert.equal(await total(a, "Turno", 370), 370, "corrección 250→220");
      await anular(a, "Drenaje 150 mL", "cama equivocada");
      assert.equal(await total(a, "Turno", 220), 220, "anulación del drenaje 150");
      await sincronizar(a, "A");
      await sincronizar(b, "B");
      await abrirCama(b, 1);
      assert.equal(await total(b, "Turno", 220), 220, "B ve el mismo total");
      const meta = async (valor) => b.textContent(`${""}.t-item:has(.t-item-valor:text-is("${valor}")) .t-item-meta`);
      assert.match(await meta("Diuresis 220 mL"), /tens1.*Corrige Diuresis 250 mL/);
      assert.match(await meta("Anulación de Drenaje 150 mL"), /tens1.*Motivo: cama equivocada/);
      assert.match(await meta("Diuresis 250 mL"), /Reemplazado por una corrección/, "el original sigue en el historial");
      assert.match(await meta("Drenaje 150 mL"), /Anulado/, "el anulado sigue en el historial");
    });

    // ── PRD §8.5: deposición sin medir ────────────────────────────────────────
    await fijar(H(10, 8, 45));
    await punto("§8.5", "una deposición sin medir aparece contada y no altera los mL", async () => {
      await abrirCama(a, 3);
      await anotar(a, { tipo: "P", clase: "Diuresis", ml: 120 });
      assert.equal(await total(a, "Turno", 120), 120);
      await anotar(a, { tipo: "P", clase: "Deposición", sinMedir: "Abundante" });
      assert.equal(await total(a, "Turno", 120), 120, "la deposición sin medir cambió los mL");
      assert.match(await a.textContent('section[aria-label="Pérdidas Turno"] .t-sinmedir'), /1 deposición sin medir.*no están en la suma/);
      await sincronizar(a, "A");
      assert.equal(await total(a, "Turno", 120), 120);
    });

    // ── Foco 2: dos teléfonos sin señal corrigen el mismo registro ────────────
    await fijar(H(10, 8, 48));
    await punto("Foco 2", "dos teléfonos sin señal corrigen el mismo registro: vale la última recibida y no hay suma doble", async () => {
      await sincronizar(b, "B");
      await A.ctx.setOffline(true);
      await B.ctx.setOffline(true);
      await abrirCama(a, 3);
      await abrirCama(b, 3);
      await corregir(a, "Diuresis 120 mL", "110");
      await corregir(b, "Diuresis 120 mL", "90");
      await A.ctx.setOffline(false);
      await sincronizar(a, "A");
      await esperar(async () => (await colaPendiente(a)) === 0);
      await dormir(50);
      await B.ctx.setOffline(false);
      await sincronizar(b, "B");
      await esperar(async () => (await colaPendiente(b)) === 0);
      await sincronizar(a, "A");
      await sincronizar(b, "B");
      assert.equal(await total(a, "Turno", 90), 90, "A: vale la de B (recibida al último)");
      assert.equal(await total(b, "Turno", 90), 90, "B: vale la suya");
      const regs = (await registrosServidor()).filter((r) => r.pid === "pid-03" && r.corrige);
      assert.equal(regs.length, 2, "las dos correcciones quedan guardadas");
    });

    // ── C: bloque «No se guardaron» ───────────────────────────────────────────
    await fijar(H(10, 8, 50));
    await punto("C-rechazo", "un registro rechazado (corrige algo ya anulado) aparece en «No se guardaron» y no suma", async () => {
      await sincronizar(b, "B");
      await B.ctx.setOffline(true);
      await abrirCama(a, 6);
      await anular(a, "Diuresis 80 mL", "duplicado");
      await sincronizar(a, "A");
      await abrirCama(b, 6);
      await corregir(b, "Diuresis 80 mL", "70");
      await B.ctx.setOffline(false);
      await sincronizar(b, "B");
      const bloque = b.locator('section[aria-label="No se guardaron"]');
      await bloque.waitFor();
      assert.match(await bloque.textContent(), /Diuresis 70 mL.*otra persona ya había anulado/);
      assert.equal(await total(b, "Turno", 0), 0, "el rechazado no suma");
      await fotoPagina(b, "07-no-se-guardaron.png");
    });

    // ── PRD §8.6: traslado de cama ────────────────────────────────────────────
    await fijar(H(10, 8, 55));
    await punto("§8.6", "paciente trasladado conserva totales y curva; el nuevo de su cama anterior parte en cero", async () => {
      await abrirCama(a, 4);
      await anotar(a, { tipo: "T", temp: "38,1" });
      await anotar(a, { tipo: "P", clase: "Diuresis", ml: 300 });
      await sincronizar(a, "A");
      censo = censo.map((f) => (f.pid === "pid-04" ? { ...f, cama: 7 } : f));
      censo.push({ pid: "pid-07", cama: 4, ingreso: H(10, 8, 52).toISOString(), sexo: "M", edad: 60 });
      await ponerCenso(censo);
      await sincronizar(a, "A");
      await aCamas(a);
      assert.match(await camaLoc(a, 7).textContent(), /38,1.*300/);
      await abrirCama(a, 7);
      assert.equal(await total(a, "Turno", 300), 300);
      assert.equal(await total(a, "Desde el ingreso", 300), 300);
      assert.match(await a.getAttribute('section[aria-label="Curva de temperatura"] svg', "aria-label"), /: 1 controles/);
      await abrirCama(a, 4);
      assert.equal(await total(a, "Turno", 0), 0);
      assert.equal(await total(a, "Desde el ingreso", 0), 0);
      assert.match(await a.getAttribute('section[aria-label="Curva de temperatura"] svg', "aria-label"), /: 0 controles/);
      assert.match(await a.textContent('section[aria-label="Anotaciones"]'), /Aún no hay nada anotado/);
    });

    // ── Foco 4: egresado con registros en cola ────────────────────────────────
    await fijar(H(10, 9, 0));
    await punto("Foco 4", "egresado con registros en cola: se aceptan y el posterior a su salida queda «revisar»", async () => {
      await ponerCenso(censo); // vistoEn = 09:00
      await sincronizar(a, "A");
      await A.ctx.setOffline(true);
      await ponerCenso(censo.filter((f) => f.pid !== "pid-05")); // egresa; vistoEn queda 09:00
      await fijar(H(10, 9, 10));
      await abrirCama(a, 5);
      await anotar(a, { tipo: "T", temp: "37,0", hora: "08:55" });
      await anotar(a, { tipo: "P", clase: "Diuresis", ml: 200 });
      await A.ctx.setOffline(false);
      await sincronizar(a, "A");
      await esperar(async () => (await colaPendiente(a)) === 0);
      const regs = (await registrosServidor()).filter((r) => r.pid === "pid-05");
      assert.equal(regs.length, 2, "los dos se aceptaron");
      assert.equal(regs.find((r) => r.tempC === 37).revisar, false, "08:55 es anterior a su salida");
      assert.equal(regs.find((r) => r.ml === 200).revisar, true, "09:10 es posterior a su salida");
      assert.equal(((await volcarIDB(a)).cola ?? []).filter((e) => e.estado === "rechazado").length, 0, "A tuvo rechazos");
    });
    await punto("Foco 4b", "en pantalla el egresado pasa a «Egresados recientes», solo lectura y con la marca «revisar»", async () => {
      await sincronizar(a, "A");
      await aCamas(a);
      assert.match(await a.textContent('section[aria-label="Egresados recientes"]'), /CAMA\s*5/);
      await abrirCama(a, 5);
      assert.match(await a.textContent(".t-aviso.warn"), /solo lectura/);
      assert.equal(await a.locator(".t-pie").count(), 0, "un egresado no debe tener botones de anotar");
      assert.equal(await item(a, "Diuresis 200 mL").locator(".t-revisar").count(), 1);
      assert.equal(await item(a, "37,0 °C").locator(".t-revisar").count(), 0);
      assert.equal(await a.locator('section[aria-label="No se guardaron"]').count(), 0);
    });

    // ── PRD §8.7: servicio del censo apagado ──────────────────────────────────
    await apagarCenso(true);
    await fijar(H(10, 9, 30));
    await punto("§8.7", "con el censo apagado la app avisa la hora de la última copia y deja seguir anotando", async () => {
      await sincronizar(a, "A");
      const ultima = JSON.parse(respuestasSync("A").at(-1).cuerpo).censoEn;
      assert.ok(ultima, "el servidor no informó censoEn");
      const franja = await a.textContent(".t-franja");
      assert.match(franja, new RegExp(`Lista de camas de las ${hhmmCl(ultima)}`));
      await abrirCama(a, 1);
      await anotar(a, { tipo: "T", temp: "37,5" });
      await sincronizar(a, "A");
      await esperar(async () => (await colaPendiente(a)) === 0);
      assert.ok((await registrosServidor()).some((r) => r.tempC === 37.5 && r.pid === "pid-01"), "no llegó al servidor");
    });
    await apagarCenso(false);

    // ── Ficha rápida: casillas directas, «Otras pérdidas» y curva oculta en el teléfono ──
    await punto("Ficha-foco", "al abrir la ficha la casilla «Temperatura °C» tiene el foco y teclado decimal", async () => {
      await sincronizar(a, "A");
      await abrirCama(a, 2);
      await esperar(async () => (await a.evaluate(() => document.activeElement?.id)) === "casilla-temp", 3_000);
      assert.equal(await a.getAttribute("#casilla-temp", "inputmode"), "decimal");
      assert.equal(await a.getAttribute("#casilla-diuresis", "inputmode"), "numeric");
    });
    await punto("Ficha-temp", "la casilla de temperatura guarda con la hora de ahora, se vacía, confirma y rechaza 50 °C con el texto de Anotar", async () => {
      await abrirCama(a, 2);
      let sec = await anotarCasilla(a, "Temperatura °C", "50");
      assert.equal(await sec.locator(".t-aviso.crit[role=alert]").textContent(), "La temperatura debe estar entre 25 y 45 °C.");
      assert.equal(await item(a, "50,0 °C").count(), 0);
      sec = await anotarCasilla(a, "Temperatura °C", "37,6");
      const horaTel = await a.evaluate(() => new Date().toLocaleTimeString("es-CL", { hour: "2-digit", minute: "2-digit", hour12: false }));
      const guardado = await sec.locator("[role=status]").textContent();
      assert.match(guardado, /^Guardado: 37,6 °C a las \d\d:\d\d\.$/);
      assert.ok(Math.abs(Date.parse(`2026-01-01T${guardado.slice(-6, -1)}`) - Date.parse(`2026-01-01T${horaTel}`)) <= 60_000, `hora ${guardado} ≠ ahora ${horaTel}`);
      assert.equal(await sec.locator("input").inputValue(), "");
      await esperar(async () => (await item(a, "37,6 °C").count()) === 1, 5_000);
      await sincronizar(a, "A");
      const r = (await registrosServidor()).find((x) => x.pid === "pid-02" && x.tempC === 37.6);
      assert.ok(r, "no llegó al servidor");
      assert.equal(hhmmCl(r.horaControl), guardado.slice(-6, -1), "el servidor no tiene la hora de ahora");
    });
    await punto("Ficha-diuresis", "la casilla de diuresis guarda y el total del turno sube al instante", async () => {
      await abrirCama(a, 2);
      const antes = await total(a, "Turno");
      const sec = await anotarCasilla(a, "Diuresis mL", "120");
      assert.match(await sec.locator("[role=status]").textContent(), /Guardado: Diuresis 120 mL/);
      assert.equal(await total(a, "Turno", antes + 120), antes + 120);
      assert.equal(await item(a, "Diuresis 120 mL").count(), 1);
      await a.evaluate(() => window.scrollTo(0, 0));
      await a.screenshot({ path: path.join(CAPTURAS, "02c-ficha-casillas.png") });
    });
    await punto("Ficha-otras", "«Otras pérdidas» abre la hoja sin Diuresis; Vómito abre Anotar con la clase fija y suma", async () => {
      await abrirCama(a, 2);
      const antes = await total(a, "Turno");
      await a.click('.t-pie button:has-text("Otras pérdidas")');
      await a.waitForSelector(".t-hoja[role=dialog]");
      const filas = (await a.locator(".t-hoja .t-fila").allTextContents()).map((t) => t.trim());
      assert.deepEqual(filas, ["Vómito", "Deposición", "Drenaje", "SNG", "Otra"]);
      await a.screenshot({ path: path.join(CAPTURAS, "03b-otras-perdidas.png") });
      await a.click('.t-hoja .t-fila:has-text("Vómito")');
      await a.waitForSelector(".t-teclado");
      assert.match(await a.textContent("h2"), /Vómito · Cama\s*2/);
      assert.equal(await a.locator(".t-clases").count(), 0);
      await teclear(a, 80);
      await a.click('.t-pie button:has-text("Guardar")');
      await a.waitForSelector('section[aria-label="Pérdidas Turno"]');
      assert.equal(await total(a, "Turno", antes + 80), antes + 80);
      assert.equal(await item(a, "Vómito 80 mL").count(), 1);
      await sincronizar(a, "A");
      assert.ok((await registrosServidor()).some((r) => r.pid === "pid-02" && r.clase === "VOMITO" && r.ml === 80), "no llegó al servidor");
    });
    await punto("Ficha-otra-nombre", "«Otra» sin nombre no se guarda; con nombre se guarda, sube y sale en el resumen en el orden de ALMA", async () => {
      // Logica.gs (el servicio viejo) no conoce `detalle`: tras sincronizar, el nombre vuelve como «Otra». Django lo conserva.
      const conDjango = process.env.E2E_TENS_SERVIDOR === "django";
      const nombre = conDjango ? "Fístula" : "(Fístula|Otra)";
      await abrirCama(a, 2);
      await a.click('.t-pie button:has-text("Otras pérdidas")');
      await a.click('.t-hoja .t-fila:has-text("Otra")');
      await a.waitForSelector("#detalle");
      assert.equal(await a.locator('button:has-text("Sin medir")').count(), 0, "«Otra» siempre se mide en mL");
      await teclear(a, 40);
      await a.click('.t-pie button:has-text("Guardar")');
      await a.waitForSelector('[role=alert]:has-text("Escribe qué pérdida es")');
      await a.fill("#detalle", "Drenaje 11.111.111-1");
      await a.click('.t-pie button:has-text("Guardar")');
      await a.waitForSelector('[role=alert]:has-text("No escribas datos del paciente")');
      await a.fill("#detalle", "Fístula");
      await a.click('.t-pie button:has-text("Guardar")');
      await a.waitForSelector('section[aria-label="Pérdidas Turno"]');
      await a.click('button:has-text("Resumen")');
      const bloque = a.locator('section[aria-label="Turno actual"]');
      await bloque.waitFor();
      assert.match(await bloque.textContent(), new RegExp(`Temperatura.*Diuresis.*Otras pérdidas.*${nombre}\\s*40 mL.*Pertenencias`, "s"));
      await a.click(".t-volver");
      await sincronizar(a, "A");
      const reg = (await registrosServidor()).find((r) => r.pid === "pid-02" && r.clase === "OTRA" && r.ml === 40);
      assert.ok(reg, "no llegó al servidor");
      if (conDjango) {
        assert.equal(reg.detalle, "Fístula");
        assert.equal(await item(a, "Fístula 40 mL").count(), 1, "el nombre se conserva después de sincronizar");
      }
    });
    await punto("Ficha-curva", "en el teléfono (390 px) la curva de temperatura no se ve; en pantalla ancha (1024 px) sí", async () => {
      await abrirCama(a, 2);
      assert.equal(await a.locator('section[aria-label="Curva de temperatura"]').isVisible(), false, "la curva se ve en el teléfono");
      assert.equal(await item(a, "37,6 °C").count(), 1, "la temperatura sigue en Anotaciones");
      await a.setViewportSize({ width: 1024, height: 900 });
      try {
        await esperar(async () => a.locator('section[aria-label="Curva de temperatura"]').isVisible(), 3_000);
      } finally {
        await a.setViewportSize(MOVIL.viewport);
      }
    });

    // Capturas principales (cama 1 trae totales, curva y lista).
    await sincronizar(a, "A");
    await aCamas(a);
    await fotoPagina(a, "01-camas.png");
    await abrirCama(a, 1);
    await fotoPagina(a, "02-paciente.png");
    await a.setViewportSize({ width: 820, height: 1180 }); // la curva solo se muestra en pantallas anchas
    await fotoElemento(a.locator('section[aria-label="Curva de temperatura"]'), "02b-paciente-curva.png");
    await a.setViewportSize(MOVIL.viewport);
    await a.click('button:has-text("Resumen")');
    await a.waitForSelector('section[aria-label="Turno anterior"]');
    await fotoPagina(a, "04-resumen.png");
    await a.click(".t-volver");
    await abrirAnotar(a, "P", "Diuresis");
    await teclear(a, "350");
    await a.evaluate(() => window.scrollTo(0, 0));
    await a.screenshot({ path: path.join(CAPTURAS, "03-anotar.png") });
    await a.click('.t-volver:has-text("Cancelar")');

    // ── Foco 5: reloj atrasado 20 min ─────────────────────────────────────────
    await fijar(H(10, 9, 40));
    await punto("Foco 5", "reloj del teléfono atrasado 20 min: aviso a pantalla completa y sin botones de anotar", async () => {
      await B.ctx.clock.setSystemTime(H(10, 9, 20));
      await sincronizar(b, "B");
      await b.waitForSelector(".t-bloqueo[role=alert]");
      assert.match(await b.textContent(".t-bloqueo"), /La hora del teléfono no coincide/);
      assert.equal(await b.locator('button:has-text("Temperatura"), button:has-text("Pérdida"), .t-cama').count(), 0);
      await b.screenshot({ path: path.join(CAPTURAS, "06-aviso-reloj.png") });
      await B.ctx.clock.setSystemTime(H(10, 9, 40));
      await b.click('button:has-text("Ya la corregí")');
      await b.waitForSelector(".t-barra", { timeout: 10_000 });
    });

    // ── C: tema oscuro ────────────────────────────────────────────────────────
    await punto("C-oscuro", "tema oscuro: fondo oscuro y textos con contraste ≥ 4,5:1 (captura revisada a ojo)", async () => {
      await a.emulateMedia({ colorScheme: "dark" });
      await abrirCama(a, 1);
      await dormir(200);
      await fotoPagina(a, "05-tema-oscuro.png");
      const r = await a.evaluate(() => {
        const rgb = (c) => (c.match(/[\d.]+/g) || []).map(Number);
        const lum = (c) => {
          const [r, g, b] = rgb(c).slice(0, 3).map((v) => {
            v /= 255;
            return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4;
          });
          return 0.2126 * r + 0.7152 * g + 0.0722 * b;
        };
        const fondo = (el) => {
          for (let e = el; e; e = e.parentElement) {
            const c = getComputedStyle(e).backgroundColor;
            const v = rgb(c);
            if (v.length === 3 || (v.length === 4 && v[3] > 0.5)) return c;
          }
          return getComputedStyle(document.documentElement).backgroundColor;
        };
        const sel = [".t-turno", ".t-persona", ".t-sync", "h2", ".ink2", ".t-total-cab h3", ".t-total-ml", ".t-desglose", ".t-sello",
          ".t-titulo-sec", ".t-item-hora", ".t-item-valor", ".t-item-meta", ".t-btn.chico", ".t-pie .t-btn.prim", ".t-curva-nav span"];
        return {
          fondoPagina: lum(getComputedStyle(document.body).backgroundColor),
          textos: sel.map((s) => {
            const el = document.querySelector(s);
            if (!el) return { s, falta: true };
            const a = lum(getComputedStyle(el).color);
            const b = lum(fondo(el));
            return { s, razon: Math.round(((Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05)) * 100) / 100 };
          })
        };
      });
      await a.emulateMedia({ colorScheme: "light" });
      assert.ok(r.fondoPagina < 0.05, `el fondo no es oscuro (luminancia ${r.fondoPagina})`);
      const faltan = r.textos.filter((t) => t.falta).map((t) => t.s);
      assert.deepEqual(faltan, [], "elementos no encontrados");
      const bajos = r.textos.filter((t) => t.razon < 4.5);
      assert.deepEqual(bajos, [], "contraste bajo 4,5:1");
    });

    // ── C: sesión vencida ─────────────────────────────────────────────────────
    // A y B entraron a las 07:40: la sesión (13 h) vence a las 20:40. A anota sin señal a las 20:35 (queda en
    // cola); a las 21:00 la sesión ya venció y la app debe volver al PIN sin perder esa cola.
    await fijar(H(10, 20, 35));
    await punto("C-sesion", "sesión vencida: vuelve a la pantalla de PIN sin perder la cola y la sube al reingresar", async () => {
      await sincronizar(a, "A");
      await A.ctx.setOffline(true);
      await abrirCama(a, 1);
      await anotar(a, { tipo: "T", temp: "37,4" });
      assert.equal(await colaPendiente(a), 1);
      await fijar(H(10, 21, 0));
      await a.click(".t-sync").catch(() => undefined); // si el reintento automático no llegó antes
      await a.waitForSelector("#pin", { timeout: 15_000 });
      assert.match(await a.textContent("[role=status]"), /La sesión venció.*sigue guardado/);
      assert.equal(await colaPendiente(a), 1, "la cola se perdió al vencer la sesión");
      await A.ctx.setOffline(false);
      await entrar(a, "tens1@ensayo.cl");
      await esperar(async () => (await colaPendiente(a)) === 0, 15_000);
      const r = (await registrosServidor()).find((x) => x.tempC === 37.4 && x.pid === "pid-01");
      assert.ok(r, "lo anotado sin sesión no llegó al servidor");
      assert.equal(r.autor, "tens1@ensayo.cl");
    });

    // ── C: deslizar la curva hacia atrás ──────────────────────────────────────
    await fijar(H(11, 9, 0));
    await punto("C-curva", "deslizar la curva hacia atrás muestra las 24 h anteriores (37,8 de ayer 08:30)", async () => {
      await sincronizar(a, "A");
      await abrirCama(a, 1);
      const svg = 'section[aria-label="Curva de temperatura"] svg';
      const antes = await a.getAttribute(svg, "aria-label");
      assert.doesNotMatch(await a.textContent(svg), /37,8/, "37,8 no debía estar en las últimas 24 h");
      assert.match(await a.textContent(svg), /37,4/);
      await a.evaluate(() => {
        const el = document.querySelector(".t-curva");
        const t = (x) => new Touch({ identifier: 1, target: el, clientX: x, clientY: 120 });
        el.dispatchEvent(new TouchEvent("touchstart", { touches: [t(80)], changedTouches: [t(80)], bubbles: true }));
        el.dispatchEvent(new TouchEvent("touchend", { touches: [], changedTouches: [t(260)], bubbles: true }));
      });
      await esperar(async () => (await a.getAttribute(svg, "aria-label")) !== antes);
      assert.match(await a.textContent(svg), /37,8/, "tras deslizar debía verse 37,8");
      assert.doesNotMatch(await a.textContent(svg), /37,4/);
      await a.setViewportSize({ width: 820, height: 1180 });
      await fotoElemento(a.locator('section[aria-label="Curva de temperatura"]'), "08-curva-atras.png");
      await a.setViewportSize(MOVIL.viewport);
    });

    // ── C: app instalada sin señal tras recargar ──────────────────────────────
    await punto("C-sw", "la app instalada (service worker de dist/tens) abre sin señal tras recargar, con sus camas", async () => {
      const ctx = await navegador.newContext({ ...MOVIL });
      await ctx.clock.install({ time: H(11, 9, 2) });
      contextosConReloj.push(ctx);
      await fijar(H(11, 9, 2));
      const pg = await ctx.newPage();
      vigilar(pg, "C");
      await pg.goto(ENLACE);
      await entrar(pg, "tens1@ensayo.cl");
      await esperar(() => pg.evaluate(() => Boolean(navigator.serviceWorker.controller)), 20_000, 300).catch(async () => {
        await pg.reload();
        await esperar(() => pg.evaluate(() => Boolean(navigator.serviceWorker.controller)), 20_000, 300);
      });
      const alcance = await pg.evaluate(async () => (await navigator.serviceWorker.ready).scope);
      assert.match(alcance, /\/tens\/$/);
      await ctx.setOffline(true);
      await pg.reload();
      await pg.waitForSelector(".t-barra", { timeout: 15_000 });
      assert.equal(await pg.title(), "Kaptus TENS");
      assert.ok((await pg.locator(".t-cama").count()) >= 6, "sin señal no mostró las camas guardadas");
      await camaLoc(pg, 1).click();
      await pg.waitForSelector('section[aria-label="Pérdidas Turno"]');
      contextosConReloj.splice(contextosConReloj.indexOf(ctx), 1);
      await ctx.close();
    });

    // ── PRD §8.10: el Kaptus de kinesiología sigue igual ──────────────────────
    await punto("§8.10", "dist/ sigue cargando Kaptus; /tens/ (tras cargar la raíz, también sin señal) da Kaptus TENS", async () => {
      const ctx = await navegador.newContext({ viewport: MOVIL.viewport });
      const pg = await ctx.newPage();
      pg.on("pageerror", (e) => errores.push("K pageerror: " + e.message));
      await pg.goto(WEB);
      assert.equal(await pg.title(), "Kaptus");
      await esperar(() => pg.evaluate(() => document.getElementById("raiz")?.children.length > 0));
      assert.doesNotMatch(await pg.textContent("body"), /Kaptus TENS/);
      await esperar(() => pg.evaluate(() => Boolean(navigator.serviceWorker.controller)), 20_000, 300);
      await pg.goto(TENS);
      assert.equal(await pg.title(), "Kaptus TENS");
      await pg.waitForSelector("textarea#enlace");
      await esperar(async () => (await pg.evaluate(async () => (await navigator.serviceWorker.getRegistrations()).length)) >= 2, 20_000, 300);
      await esperar(async () => pg.evaluate(async () => {
        const r = await navigator.serviceWorker.getRegistration(location.href);
        return Boolean(r && r.active && r.scope.endsWith("/tens/"));
      }), 20_000, 300);
      await ctx.setOffline(true);
      await pg.goto(TENS);
      assert.equal(await pg.title(), "Kaptus TENS", "sin señal /tens/ no dio Kaptus TENS");
      await pg.goto(WEB);
      assert.equal(await pg.title(), "Kaptus", "sin señal la raíz no dio Kaptus");
      await ctx.close();
    });

    // ── PRD §8.9: cinco PIN errados ───────────────────────────────────────────
    await punto("§8.9", "cinco PIN errados bloquean a la persona (y el PIN correcto después sigue bloqueado)", async () => {
      const ctx = await navegador.newContext({ ...MOVIL, serviceWorkers: "block" });
      await ctx.clock.install({ time: H(11, 9, 5) });
      contextosConReloj.push(ctx);
      await fijar(H(11, 9, 5));
      const pg = await ctx.newPage();
      vigilar(pg, "P");
      await pg.goto(ENLACE);
      await pg.waitForSelector("#correo");
      await pg.fill("#correo", "tens2@ensayo.cl");
      const intento = async (pin) => {
        const antes = respuestas.filter((r) => r.pagina === "P").length;
        await pg.fill("#pin", pin);
        await pg.click("button[type=submit]");
        await esperar(() => respuestas.filter((r) => r.pagina === "P").length > antes);
        await dormir(200);
        return pg.textContent("[role=alert]");
      };
      for (let i = 1; i <= 4; i++) assert.match(await intento("9999"), /Correo o PIN incorrecto/, `intento ${i}`);
      assert.match(await intento("9999"), /bloqueado/, "el quinto debía bloquear");
      assert.match(await intento("1234"), /bloqueado/, "el PIN correcto no debe desbloquear");
      assert.equal(await pg.locator(".t-barra").count(), 0);
      contextosConReloj.splice(contextosConReloj.indexOf(ctx), 1); // cerrado: ya no se le fija la hora
      await ctx.close();
    });

    // ── PRD §9: pertenencias (R27–R35) ────────────────────────────────────────
    const exec = async (c) => (await fetch(EXEC, { method: "POST", body: JSON.stringify({ llave: "ensayo", ...c }) })).json();
    const pertServidor = async () => (await ctl("/_ensayo/pertenencias")).pertenencias.filter((f) => f.pid === "pid-03");
    let sesion2 = null;
    /** Otra persona (tens3; tens2 quedó bloqueada en §8.9) guarda directo en el servicio, como lo haría su teléfono. */
    const pertDirecta = async (fila) => {
      if (!sesion2) sesion2 = (await exec({ accion: "entrar", correo: "tens3@ensayo.cl", pin: "1234" })).sesion;
      const r = await exec({ accion: "sincronizar", sesion: sesion2, registros: [], desde: "", pertenencias: [fila] });
      assert.equal(r.ok, true, "sincronizar directo: " + JSON.stringify(r));
      return r.pertenencias;
    };
    const filaDirecta = (previo, texto, p = {}) => ({
      id: "directa-" + Math.random().toString(36).slice(2), pid: "pid-03", cama: 3, tipo: "VERSION", texto, entrega: [],
      recibe: null, anticipada: false, previo, escritoEn: horaFijada.toISOString(), ...p
    });
    async function abrirPertenencias(pg, cama) {
      await abrirCama(pg, cama);
      await pg.click(".t-fila-pert");
      await pg.waitForSelector('section[aria-label="Lista vigente"], section[aria-label="Lista cerrada"]');
    }
    const guardarBloc = async (pg, texto) => {
      await pg.fill("#bloc", texto);
      await pg.click('section[aria-label="Lista vigente"] button:has-text("Guardar")');
      await pg.waitForSelector('[role=status]:has-text("versión nueva")');
    };
    const LISTA1 = "Celular negro con funda\nAnillo dorado\nRopa en bolsa";
    const LISTA2 = LISTA1 + "\nLentes ópticos";

    await fijar(H(11, 9, 10));
    await punto("P-crear", "pertenencias: se crea la lista (versión 1), llega al servicio con el nombre de DOTACION como autor y sin sección de cambios", async () => {
      await sincronizar(a, "A");
      await abrirPertenencias(a, 3);
      assert.match(await a.textContent('label[for="bloc"]'), /Sin nombres ni RUT/);
      await guardarBloc(a, LISTA1);
      await sincronizar(a, "A");
      const filas = await pertServidor();
      assert.equal(filas.length, 1);
      assert.equal(filas[0].version, 1);
      assert.equal(filas[0].autor, "TENS Uno (ensayo)");
      assert.equal(filas[0].texto, LISTA1);
      assert.equal(await a.locator('section[aria-label="Historial de pertenencias"]').count(), 1, "la primera versión ya dice quién y cuándo");
    });
    await punto("P-rut", "un texto con forma de RUT: la app avisa y no deja guardar; el servicio lo rechaza con RUT", async () => {
      await a.fill("#bloc", LISTA1 + "\nCédula 12.345.678-5");
      assert.match(await a.textContent('section[aria-label="Lista vigente"] [role=alert]'), /Parece un RUT/);
      assert.equal(await a.locator('section[aria-label="Lista vigente"] button:has-text("Guardar")').isDisabled(), true);
      await a.evaluate(() => window.scrollTo(0, 0));
      await a.screenshot({ path: path.join(CAPTURAS, "10-pertenencias-rut.png") });
      const v1 = (await pertServidor())[0];
      const r = await pertDirecta(filaDirecta(v1.id, "Reloj\nRUT 12345678-K"));
      assert.equal(r.rechazados[0]?.motivo, "RUT");
      assert.equal((await pertServidor()).length, 1, "el texto con RUT llegó a la hoja");
    });
    await fijar(H(11, 9, 15));
    await punto("P-editar", "editar crea la versión 2; el historial muestra las dos con autor y hora", async () => {
      await guardarBloc(a, LISTA2);
      await sincronizar(a, "A");
      const filas = await pertServidor();
      assert.deepEqual(filas.map((f) => f.version), [1, 2]);
      const hist = a.locator('section[aria-label="Historial de pertenencias"] .t-pert-version');
      await esperar(async () => (await hist.count()) === 2);
      assert.match(await hist.nth(0).textContent(), /TENS Uno \(ensayo\).*Versión 2.*Lentes ópticos/s);
      assert.match(await hist.nth(1).textContent(), /TENS Uno \(ensayo\).*Versión 1/s);
      assert.doesNotMatch(await hist.nth(1).textContent(), /Lentes/);
      await fotoPagina(a, "10-pertenencias-editar.png");
    });
    await fijar(H(11, 9, 20));
    await punto("P-conflicto", "dos personas editan: la versión sin señal basada en una vieja se rechaza (VERSION) y se ofrece recuperar el texto", async () => {
      await A.ctx.setOffline(true);
      await guardarBloc(a, LISTA2 + "\nCargador");
      const v2 = (await pertServidor()).at(-1);
      const r = await pertDirecta(filaDirecta(v2.id, LISTA2 + "\nAudífonos"));
      assert.equal(r.rechazados.length, 0, "la de tens3 debía entrar");
      await A.ctx.setOffline(false);
      await sincronizar(a, "A");
      const bloque = a.locator('section[aria-label="No se guardaron"]');
      await bloque.waitFor();
      assert.match(await bloque.textContent(), /Otra persona guardó la lista antes/);
      assert.match(await bloque.textContent(), /Cargador/);
      assert.equal(await bloque.locator('button:has-text("Usar mi texto")').count(), 1);
      assert.match(await a.locator('section[aria-label="Historial de pertenencias"] .t-pert-version').first().textContent(), /TENS Tres \(ensayo\).*Versión 3/s);
      assert.match(await a.inputValue("#bloc"), /Audífonos/, "el bloc debía mostrar la versión vigente del servidor");
      await fotoPagina(a, "10-pertenencias-conflicto.png");
      await bloque.locator('button:has-text("Descartar")').click();
      await esperar(async () => (await a.locator('section[aria-label="No se guardaron"]').count()) === 0);
      assert.deepEqual((await pertServidor()).map((f) => f.version), [1, 2, 3]);
    });
    await punto("P-telefono", "en el teléfono (390 px) no aparece «Imprimir»", async () => {
      assert.equal(await a.locator('button:has-text("Imprimir")').isVisible(), false);
    });
    await fijar(H(11, 9, 25));
    await punto("P-entrega", "al egreso se revisa ítem por ítem a quién se entrega (parentesco/rol) y la lista queda cerrada", async () => {
      await ponerCenso(censo.filter((f) => f.pid !== "pid-05" && f.pid !== "pid-03"));
      await fijar(H(11, 9, 27));
      await sincronizar(a, "A");
      await abrirPertenencias(a, 3);
      assert.equal(await a.locator("#bloc").count(), 0, "egresado: el bloc ya no se edita");
      await a.click('button:has-text("Entrega al egreso")');
      await a.waitForSelector('section[aria-label="Entrega al egreso"]');
      assert.equal(await a.locator("#sale-hoy").count(), 0, "fuera del censo no se pide «sale hoy»");
      await a.fill("#recibe", "hija");
      const filas = a.locator(".t-entrega-item");
      assert.equal(await filas.count(), 5);
      await filas.nth(1).locator("input[type=checkbox]").uncheck();
      await filas.nth(2).locator(".t-entrega-a").fill("servicio de destino");
      await fotoElemento(a.locator('section[aria-label="Entrega al egreso"]'), "10-pertenencias-entrega.png");
      await a.click('button:has-text("Revisar y cerrar")');
      await a.waitForSelector(".panel-flotante");
      assert.match(await a.textContent(".panel-flotante"), /4 de 5 cosas/);
      await a.click('.panel-flotante button:has-text("Cerrar lista")');
      await a.waitForSelector('section[aria-label="Lista cerrada"]');
      await sincronizar(a, "A");
      const ultima = (await pertServidor()).at(-1);
      assert.equal(ultima.tipo, "ENTREGA");
      assert.equal(ultima.version, 4);
      assert.equal(ultima.cerrada, true);
      assert.equal(ultima.recibe, "hija");
      assert.deepEqual(JSON.parse(ultima.entrega).map((x) => [x.entregado, x.a]), [
        [true, "hija"], [false, ""], [true, "servicio de destino"], [true, "hija"], [true, "hija"]
      ]);
    });
    await punto("P-cerrada", "lista cerrada: sin bloc ni botón de entrega, y el servicio rechaza otra versión (CERRADA)", async () => {
      assert.equal(await a.locator("#bloc").count(), 0);
      assert.equal(await a.locator('button:has-text("Entrega al egreso")').count(), 0);
      assert.match(await a.textContent('section[aria-label="Lista cerrada"]'), /Recibe: hija.*Ya no se edita/s);
      await fotoPagina(a, "10-pertenencias-cerrada.png");
      const ultima = (await pertServidor()).at(-1);
      const r = await pertDirecta(filaDirecta(ultima.id, "Otra cosa"));
      assert.equal(r.rechazados[0]?.motivo, "CERRADA");
      await abrirCama(a, 3);
      assert.match(await a.textContent(".t-fila-pert"), /lista cerrada/);
    });
    await punto("P-imprimir", "en PC (1024 px) hay «Imprimir» y la hoja imprimible trae cama, ingreso, lista, historial, entrega y firmas", async () => {
      await a.setViewportSize({ width: 1024, height: 900 });
      try {
        await abrirPertenencias(a, 3);
        assert.equal(await a.locator('button:has-text("Imprimir")').isVisible(), true);
        assert.equal(await a.locator(".t-imprimible").isVisible(), false, "la hoja no se ve en pantalla");
        await a.emulateMedia({ media: "print" });
        const hoja = a.locator(".t-imprimible");
        assert.equal(await hoja.isVisible(), true);
        assert.equal(await a.locator(".t-barra").isVisible(), false);
        assert.equal(await a.locator('section[aria-label="Historial de pertenencias"]').isVisible(), false);
        const t = await hoja.textContent();
        assert.match(t, /Cama3/);
        assert.match(t, /Ingreso05-12-2026 09:00/);
        assert.match(t, /Lista vigente · versión 3 · TENS Tres \(ensayo\)/);
        assert.match(t, /Recibe: hija/);
        assert.match(t, /servicio de destino/);
        assert.equal(await hoja.locator(".t-imp-tabla").nth(1).locator("tbody tr").count(), 3, "historial de 3 versiones");
        assert.match(t, /Entrega \(TENS\): nombre y firma/);
        assert.match(t, /Recibe \(parentesco o rol\): nombre y firma/);
        await a.screenshot({ path: path.join(CAPTURAS, "10-pertenencias-imprimible-pc.png"), fullPage: true });
      } finally {
        await a.emulateMedia({ media: "screen" });
        await a.setViewportSize(MOVIL.viewport);
      }
    });

    // ── PRD §8.8: nada con nombre ni RUT llega al teléfono ────────────────────
    await punto("§8.8", "en lo que llega al teléfono (respuestas de red e IndexedDB kaptus-tens) no hay nombre ni RUT", async () => {
      const prohibidas = new Set(["rut", "edad", "nombrePaciente", "diagnostico"]);
      const rutRe = /\b\d{1,2}\.?\d{3}\.?\d{3}-[\dkK]\b/;
      const hallazgos = [];
      const revisar = (v, ruta) => {
        if (typeof v === "string") {
          if (v.includes(NOMBRE_FICTICIO) || v.includes(RUT_FICTICIO) || rutRe.test(v)) hallazgos.push(`${ruta} = ${v}`);
        } else if (Array.isArray(v)) v.forEach((x, i) => revisar(x, `${ruta}[${i}]`));
        else if (v && typeof v === "object") {
          for (const [k, x] of Object.entries(v)) {
            if (prohibidas.has(k)) hallazgos.push(`${ruta}.${k}`);
            if (k === "nombre" && !/\.persona$/.test(ruta)) hallazgos.push(`${ruta}.nombre`);
            revisar(x, `${ruta}.${k}`);
          }
        }
      };
      let n = 0;
      for (const r of respuestas) {
        if (r.cuerpo.includes(NOMBRE_FICTICIO) || r.cuerpo.includes(RUT_FICTICIO)) hallazgos.push(`respuesta cruda a ${r.pagina}`);
        try {
          revisar(JSON.parse(r.cuerpo), "respuesta");
          n += 1;
        } catch {}
      }
      assert.ok(n > 20, `pocas respuestas inspeccionadas (${n})`);
      for (const [nombre, pg] of [["A", a], ["B", b]]) {
        revisar(await volcarIDB(pg), `idb${nombre}`);
        const ls = await pg.evaluate(() => JSON.stringify(Object.fromEntries(Object.entries(localStorage))));
        if (ls.includes(NOMBRE_FICTICIO) || ls.includes(RUT_FICTICIO)) hallazgos.push(`localStorage ${nombre}`);
      }
      assert.deepEqual(hallazgos, []);
      console.log(`                 (${n} respuestas del servicio y 2 bases locales inspeccionadas)`);
    });

    await punto("extra", "sin errores de JavaScript en las páginas durante el recorrido", async () => {
      assert.deepEqual(errores, []);
    });
  } catch (e) {
    console.error("\nLa prueba se interrumpió:", e && e.stack ? e.stack : e);
    resultados.push({ id: "interrupción", estado: "FALLA", frase: String(e && e.message) });
  } finally {
    await navegador?.close().catch(() => undefined);
    servidor.kill();
    vista.kill();
  }

  const cuenta = (s) => resultados.filter((r) => r.estado === s).length;
  console.log(`\n${cuenta("OK")} OK · ${cuenta("FALLA")} FALLA · ${cuenta("NO VERIFICADO")} NO VERIFICADO · capturas en ${path.relative(RAIZ, CAPTURAS)}/`);
  process.exitCode = cuenta("FALLA") > 0 ? 1 : 0;
})();
