import { describe, expect, it } from "vitest";
import { totales } from "../core/sumas";
import { itemsDeTexto, pareceRut } from "../core/pertenencias";
import { CONFIG_POR_DEFECTO, type PacienteTens, type RegistroTens } from "../core/tipos";
import { almacenMemoria, cargarLogica, utilNode, type Fila, type RespuestaTens } from "./cargar";

const L = cargarLogica();
const LLAVE = "llave-de-prueba";
const PIN = "1234";

/** 8-dic-2026 a las 10:00, hora local (turno día). */
const AHORA = new Date(2026, 11, 8, 10, 0);
const iso = (d: Date) => d.toISOString();
const hace = (min: number, desde = AHORA) => new Date(desde.getTime() - min * 60_000);
const despues = (min: number, desde = AHORA) => new Date(desde.getTime() + min * 60_000);

/** Filas del origen del censo, con datos que el servicio debe descartar (nombre, RUT, edad exacta, diagnóstico). */
function filasCenso(pids: readonly string[]): Fila[] {
  return pids.map((pid, i) => ({
    pid,
    cama: i + 1,
    ingreso: iso(new Date(2026, 11, 5, 9, 0)),
    sexo: i % 2 ? "M" : "F",
    edad: 63 + i,
    nombre: "Paciente Ficticio " + i,
    rut: "11.111.11" + i + "-1",
    diagnostico: "Diagnóstico ficticio"
  }));
}

function preparar(ahora = AHORA) {
  const a = almacenMemoria({ LLAVE_HASH: utilNode.sha256(LLAVE), PIMIENTA: "pimienta-de-prueba" });
  a.reemplazar("DOTACION", [
    { correo: "tens1@ensayo.cl", nombre: "TENS Uno", turno: "T1", rol: "TENS", estado: "ACTIVA" },
    { correo: "tens2@ensayo.cl", nombre: "TENS Dos", turno: "T2", rol: "TENS", estado: "ACTIVA" }
  ]);
  expect(L.tensRefrescarCenso(a, ahora, filasCenso(["pid-01", "pid-02", "pid-03"])).ok).toBe(true);
  return a;
}

type Almacen = ReturnType<typeof preparar>;

function pedir(a: Almacen, cuerpo: Record<string, unknown>, ahora = AHORA): RespuestaTens {
  return L.tensProcesar({ llave: LLAVE, ...cuerpo }, a, ahora, utilNode);
}

function activar(a: Almacen, correo: string, pin = PIN, ahora = AHORA): RespuestaTens {
  const codigo = L.tensCodigoActivacion(a, correo, utilNode, ahora);
  expect(codigo).toBeTypeOf("string");
  return pedir(a, { accion: "activar", correo, codigo, pin }, ahora);
}

function sesion(r: RespuestaTens): string {
  expect(r).toMatchObject({ ok: true });
  const s = (r as Record<string, unknown>)["sesion"];
  expect(s).toBeTypeOf("string");
  return s as string;
}

function registro(parcial: Record<string, unknown>): Record<string, unknown> {
  return {
    id: "r-" + Math.random().toString(36).slice(2),
    pid: "pid-01",
    cama: 1,
    tipo: "PERDIDA",
    horaControl: iso(hace(30)),
    tempC: null,
    clase: "DIURESIS",
    ml: 100,
    noMedida: null,
    obs: null,
    autor: "",
    corrige: null,
    anulado: false,
    motivo: null,
    recibidoEn: null,
    revisar: false,
    ...parcial
  };
}

function sincronizar(a: Almacen, s: string, registros: unknown[], ahora = AHORA, desde = "") {
  return pedir(a, { accion: "sincronizar", sesion: s, registros, desde }, ahora) as Record<string, unknown>;
}

function llaves(v: unknown, acc = new Set<string>()): Set<string> {
  if (Array.isArray(v)) v.forEach((x) => llaves(x, acc));
  else if (v && typeof v === "object") {
    for (const [k, x] of Object.entries(v)) {
      acc.add(k);
      llaves(x, acc);
    }
  }
  return acc;
}

describe("entrar y activar", () => {
  it("PIN correcto → sesión, vence en 13 horas y trae persona y config", () => {
    const a = preparar();
    activar(a, "tens1@ensayo.cl");
    const r = pedir(a, { accion: "entrar", correo: "TENS1@ensayo.cl ", pin: PIN });
    sesion(r);
    expect(r).toMatchObject({
      ok: true,
      vence: iso(despues(13 * 60)),
      persona: { nombre: "TENS Uno", rol: "TENS" },
      config: { horaDia: 8, horaNoche: 20, tempMin: 34, tempMax: 41, mlMax: 2000 },
      servidorEn: iso(AHORA)
    });
  });

  it("5 PIN errados → BLOQUEADA y el sexto correcto sigue bloqueado", () => {
    const a = preparar();
    activar(a, "tens1@ensayo.cl");
    const errores = [1, 2, 3, 4, 5].map(() => pedir(a, { accion: "entrar", correo: "tens1@ensayo.cl", pin: "9999" }));
    expect(errores.slice(0, 4).every((r) => !r.ok && r.error === "PIN")).toBe(true);
    expect(errores[4]).toEqual({ ok: false, error: "BLOQUEADA" });
    expect(pedir(a, { accion: "entrar", correo: "tens1@ensayo.cl", pin: PIN })).toEqual({ ok: false, error: "BLOQUEADA" });
    expect(L.tensDesbloquear(a, "tens1@ensayo.cl", AHORA)).toBe(true);
    sesion(pedir(a, { accion: "entrar", correo: "tens1@ensayo.cl", pin: PIN }));
  });

  it("el bloqueo cierra la sesión abierta (R21)", () => {
    const a = preparar();
    const s = sesion(activar(a, "tens1@ensayo.cl"));
    for (let i = 0; i < 5; i++) pedir(a, { accion: "entrar", correo: "tens1@ensayo.cl", pin: "0000" });
    expect(sincronizar(a, s, [])).toEqual({ ok: false, error: "SESION" });
  });

  it("código de activación usado dos veces → CODIGO", () => {
    const a = preparar();
    const codigo = L.tensCodigoActivacion(a, "tens1@ensayo.cl", utilNode, AHORA);
    sesion(pedir(a, { accion: "activar", correo: "tens1@ensayo.cl", codigo, pin: PIN }));
    expect(pedir(a, { accion: "activar", correo: "tens1@ensayo.cl", codigo, pin: "5678" })).toEqual({ ok: false, error: "CODIGO" });
    // El PIN sigue siendo el primero.
    sesion(pedir(a, { accion: "entrar", correo: "tens1@ensayo.cl", pin: PIN }));
  });

  it("sin activar → SIN_ACTIVAR; correo desconocido → PIN; desactivada → DESACTIVADA", () => {
    const a = preparar();
    expect(pedir(a, { accion: "entrar", correo: "tens1@ensayo.cl", pin: PIN })).toEqual({ ok: false, error: "SIN_ACTIVAR" });
    expect(pedir(a, { accion: "entrar", correo: "nadie@ensayo.cl", pin: PIN })).toEqual({ ok: false, error: "PIN" });
    activar(a, "tens2@ensayo.cl");
    L.tensDesactivar(a, "tens2@ensayo.cl", AHORA);
    expect(pedir(a, { accion: "entrar", correo: "tens2@ensayo.cl", pin: PIN })).toEqual({ ok: false, error: "DESACTIVADA" });
  });

  it("el PIN debe tener de 4 a 8 dígitos y no se guarda ni se registra en claro", () => {
    const a = preparar();
    const codigo = L.tensCodigoActivacion(a, "tens1@ensayo.cl", utilNode, AHORA);
    expect(pedir(a, { accion: "activar", correo: "tens1@ensayo.cl", codigo, pin: "12a4" })).toEqual({ ok: false, error: "PIN" });
    expect(pedir(a, { accion: "activar", correo: "tens1@ensayo.cl", codigo, pin: "123456789" })).toEqual({ ok: false, error: "PIN" });
    sesion(pedir(a, { accion: "activar", correo: "tens1@ensayo.cl", codigo, pin: "48151623" }));
    const todo = JSON.stringify(a.hojas) + JSON.stringify(a.props);
    expect(todo).not.toContain("48151623");
    expect(todo).not.toContain(String(codigo));
    const fila = a.hojas["DOTACION"]!.find((f) => f["correo"] === "tens1@ensayo.cl")!;
    expect(fila["huella"]).toBe(utilNode.sha256(String(fila["sal"]) + "48151623" + "pimienta-de-prueba"));
  });

  it("llave equivocada → LLAVE; salir cierra la sesión", () => {
    const a = preparar();
    expect(L.tensProcesar({ llave: "otra", accion: "entrar" }, a, AHORA, utilNode)).toEqual({ ok: false, error: "LLAVE" });
    const s = sesion(activar(a, "tens1@ensayo.cl"));
    expect(pedir(a, { accion: "salir", sesion: s })).toEqual({ ok: true });
    expect(sincronizar(a, s, [])).toEqual({ ok: false, error: "SESION" });
  });

  it("la sesión vence a las 13 horas (R16)", () => {
    const a = preparar();
    const s = sesion(activar(a, "tens1@ensayo.cl"));
    expect(sincronizar(a, s, [], despues(13 * 60 - 1)).ok).toBe(true);
    expect(sincronizar(a, s, [], despues(13 * 60))).toEqual({ ok: false, error: "SESION" });
  });

  it("un cuerpo inválido no filtra detalles internos", () => {
    const a = preparar();
    for (const cuerpo of [null, 42, "x", { llave: LLAVE, accion: "sincronizar", sesion: { raro: 1 }, registros: "no" }]) {
      const r = L.tensProcesar(cuerpo, a, AHORA, utilNode);
      expect(r.ok).toBe(false);
      expect(Object.keys(r).sort()).toEqual(["error", "ok"]);
    }
  });
});

describe("sincronizar", () => {
  it("mismo lote dos veces → una sola fila y aceptados completo las dos veces", () => {
    const a = preparar();
    const s = sesion(activar(a, "tens1@ensayo.cl"));
    const lote = [registro({ id: "a1" }), registro({ id: "a2", ml: 200 }), registro({ id: "a3", tipo: "TEMPERATURA", clase: null, ml: null, tempC: 37.2 })];
    const r1 = sincronizar(a, s, lote);
    const r2 = sincronizar(a, s, lote, despues(1));
    expect(r1["aceptados"]).toEqual(["a1", "a2", "a3"]);
    expect(r2["aceptados"]).toEqual(["a1", "a2", "a3"]);
    expect(r2["rechazados"]).toEqual([]);
    expect(a.hojas["REGISTROS"]!.length).toBe(3);
  });

  it("Foco 3: reenvío del lote tras un corte → cero duplicados, «aceptado» y sin doble suma", () => {
    const a = preparar();
    const s = sesion(activar(a, "tens1@ensayo.cl"));
    const lote = [registro({ id: "c1", ml: 300 }), registro({ id: "c1", ml: 300 })];
    sincronizar(a, s, lote); // la respuesta «se pierde» en el corte
    const r = sincronizar(a, s, lote, despues(2));
    expect(r["aceptados"]).toEqual(["c1", "c1"]);
    expect(a.hojas["REGISTROS"]!.filter((f) => f["id"] === "c1").length).toBe(1);
    expect(r["totales"]).toMatchObject({ "pid-01": { turno: { ml: 300 } } });
  });

  it("el autor lo fija la sesión: el enviado por el cliente se ignora; recibidoEn = ahora", () => {
    const a = preparar();
    const s = sesion(activar(a, "tens1@ensayo.cl"));
    sincronizar(a, s, [registro({ id: "b1", autor: "tens2@ensayo.cl", recibidoEn: "2020-01-01T00:00:00.000Z", revisar: true })]);
    expect(a.hojas["REGISTROS"]![0]).toMatchObject({ id: "b1", autor: "tens1@ensayo.cl", recibidoEn: iso(AHORA), revisar: false });
  });

  it("dos correcciones del mismo registro → ambas guardadas", () => {
    const a = preparar();
    const s = sesion(activar(a, "tens1@ensayo.cl"));
    sincronizar(a, s, [registro({ id: "o1", ml: 350 })]);
    const r = sincronizar(a, s, [registro({ id: "k1", ml: 150, corrige: "o1" }), registro({ id: "k2", ml: 250, corrige: "o1" })], despues(1));
    expect(r["aceptados"]).toEqual(["k1", "k2"]);
    expect(a.hojas["REGISTROS"]!.map((f) => f["id"])).toEqual(["o1", "k1", "k2"]);
  });

  it("Foco 2: dos teléfonos corrigen el mismo registro → vale la última recibida, sin suma doble", () => {
    const a = preparar();
    const s1 = sesion(activar(a, "tens1@ensayo.cl"));
    const s2 = sesion(activar(a, "tens2@ensayo.cl"));
    sincronizar(a, s1, [registro({ id: "o1", ml: 350 }), registro({ id: "o2", ml: 100, clase: "VOMITO" })]);
    // Ambos corrigieron sin señal; el teléfono 2 llega primero, el 1 después.
    sincronizar(a, s2, [registro({ id: "x2", ml: 250, corrige: "o1" })], despues(5));
    const r = sincronizar(a, s1, [registro({ id: "x1", ml: 150, corrige: "o1" })], despues(6));
    expect(r["totales"]).toMatchObject({ "pid-01": { turno: { ml: 250, porClase: { DIURESIS: 150, VOMITO: 100 } } } });
  });

  it("corregir un registro anulado → ANULADO (R12); corregir uno inexistente → CORRIGE", () => {
    const a = preparar();
    const s = sesion(activar(a, "tens1@ensayo.cl"));
    sincronizar(a, s, [registro({ id: "o1" }), registro({ id: "n1", corrige: "o1", anulado: true, motivo: "error de cama" })]);
    const r = sincronizar(a, s, [registro({ id: "k1", ml: 90, corrige: "o1" }), registro({ id: "k2", corrige: "n1" }), registro({ id: "k3", corrige: "fantasma" })], despues(1));
    expect(r["rechazados"]).toEqual([
      { id: "k1", motivo: "ANULADO" },
      { id: "k2", motivo: "ANULADO" },
      { id: "k3", motivo: "CORRIGE" }
    ]);
  });

  it("paciente desconocido → PACIENTE; registro mal formado → FORMATO", () => {
    const a = preparar();
    const s = sesion(activar(a, "tens1@ensayo.cl"));
    const r = sincronizar(a, s, [
      registro({ id: "p1", pid: "pid-99" }),
      registro({ id: "p2", ml: -5 }),
      registro({ id: "p3", ml: null, noMedida: null }),
      registro({ id: "p4", tipo: "TEMPERATURA", clase: null, ml: null, tempC: null }),
      registro({ id: "p5", horaControl: "ayer" })
    ]);
    expect(r["aceptados"]).toEqual([]);
    expect(r["rechazados"]).toEqual([
      { id: "p1", motivo: "PACIENTE" },
      { id: "p2", motivo: "FORMATO" },
      { id: "p3", motivo: "FORMATO" },
      { id: "p4", motivo: "FORMATO" },
      { id: "p5", motivo: "FORMATO" }
    ]);
    expect(a.hojas["REGISTROS"] ?? []).toEqual([]);
  });

  it("egresado: registro anterior a vistoEn → revisar false; posterior → true", () => {
    const a = preparar(hace(60));
    const s = sesion(activar(a, "tens1@ensayo.cl"));
    // pid-03 deja de aparecer en el censo: su vistoEn queda en hace(60).
    L.tensRefrescarCenso(a, AHORA, filasCenso(["pid-01", "pid-02"]));
    const r = sincronizar(a, s, [
      registro({ id: "e1", pid: "pid-03", horaControl: iso(hace(70)) }),
      registro({ id: "e2", pid: "pid-03", horaControl: iso(hace(50)) })
    ]);
    expect(r["aceptados"]).toEqual(["e1", "e2"]);
    const filas = a.hojas["REGISTROS"]!;
    expect(filas.find((f) => f["id"] === "e1")!["revisar"]).toBe(false);
    expect(filas.find((f) => f["id"] === "e2")!["revisar"]).toBe(true);
  });

  it("Foco 4: paciente egresado con registros en cola → se aceptan y los posteriores a su salida quedan revisar", () => {
    const t0 = new Date(2026, 11, 8, 2, 0);
    const a = preparar(t0);
    const s = sesion(activar(a, "tens1@ensayo.cl", PIN, t0));
    // Sin señal desde las 02:00, el teléfono anota a las 02:30 y 03:30; el paciente egresa a las 03:00.
    L.tensRefrescarCenso(a, new Date(2026, 11, 8, 3, 0), filasCenso(["pid-01", "pid-02"]));
    L.tensRefrescarCenso(a, new Date(2026, 11, 8, 3, 1), filasCenso(["pid-01"]));
    const vuelta = new Date(2026, 11, 8, 4, 0);
    const r = sincronizar(a, s, [
      registro({ id: "q1", pid: "pid-02", horaControl: iso(new Date(2026, 11, 8, 2, 30)) }),
      registro({ id: "q2", pid: "pid-02", horaControl: iso(new Date(2026, 11, 8, 3, 30)) })
    ], vuelta);
    expect(r["aceptados"]).toEqual(["q1", "q2"]);
    const novedades = r["novedades"] as Fila[];
    expect(novedades.find((f) => f["id"] === "q1")!["revisar"]).toBe(false);
    expect(novedades.find((f) => f["id"] === "q2")!["revisar"]).toBe(true);
    const pacientes = r["pacientes"] as Fila[];
    expect(pacientes.find((p) => p["pid"] === "pid-02")).toMatchObject({ ocupando: false, vistoEn: iso(new Date(2026, 11, 8, 3, 0)) });
  });

  it("sesión de una persona desactivada → SESION", () => {
    const a = preparar();
    const s = sesion(activar(a, "tens2@ensayo.cl"));
    expect(sincronizar(a, s, []).ok).toBe(true);
    expect(L.tensDesactivar(a, "tens2@ensayo.cl", AHORA)).toBe(true);
    expect(sincronizar(a, s, [])).toEqual({ ok: false, error: "SESION" });
    // Lo que anotó no se borra.
  });

  it("CONFIG.escritura = false → SOLO_LECTURA, pero se puede leer", () => {
    const a = preparar();
    const s = sesion(activar(a, "tens1@ensayo.cl"));
    a.reemplazar("CONFIG", [{ clave: "escritura", valor: "false" }]);
    expect(sincronizar(a, s, [registro({ id: "z1" })])).toEqual({ ok: false, error: "SOLO_LECTURA" });
    expect(sincronizar(a, s, []).ok).toBe(true);
  });

  it("la respuesta de sincronizar no lleva nombre, rut, edad ni diagnóstico", () => {
    const a = preparar();
    const s = sesion(activar(a, "tens1@ensayo.cl"));
    const r = sincronizar(a, s, [registro({ id: "s1" })]);
    const k = llaves(r);
    for (const prohibida of ["nombre", "rut", "edad", "diagnostico"]) expect(k.has(prohibida)).toBe(false);
    expect(JSON.stringify(r)).not.toContain("Ficticio");
    expect(r["pacientes"]).toEqual([
      { pid: "pid-01", cama: 1, ingreso: iso(new Date(2026, 11, 5, 9, 0)), sexo: "F", rangoEdad: "60–64", ocupando: true, vistoEn: iso(AHORA) },
      { pid: "pid-02", cama: 2, ingreso: iso(new Date(2026, 11, 5, 9, 0)), sexo: "M", rangoEdad: "60–64", ocupando: true, vistoEn: iso(AHORA) },
      { pid: "pid-03", cama: 3, ingreso: iso(new Date(2026, 11, 5, 9, 0)), sexo: "F", rangoEdad: "65–69", ocupando: true, vistoEn: iso(AHORA) }
    ]);
    expect(r["censoEn"]).toBe(iso(AHORA));
    // Tampoco el CENSO guardado.
    expect(llaves(a.hojas["CENSO"]).has("edad")).toBe(false);
    expect(JSON.stringify(a.hojas["CENSO"])).not.toContain("Ficticio");
  });

  it("novedades: solo lo recibido después de `desde`, y `hasta` avanza", () => {
    const a = preparar();
    const s = sesion(activar(a, "tens1@ensayo.cl"));
    const r1 = sincronizar(a, s, [registro({ id: "v1" })]);
    expect(r1["hasta"]).toBe(iso(AHORA));
    const r2 = sincronizar(a, s, [registro({ id: "v2" })], despues(1), r1["hasta"] as string);
    expect((r2["novedades"] as Fila[]).map((f) => f["id"])).toEqual(["v2"]);
    expect(r2["hasta"]).toBe(iso(despues(1)));
    const r3 = sincronizar(a, s, [], despues(2), r2["hasta"] as string);
    expect(r3["novedades"]).toEqual([]);
    expect(r3["hasta"]).toBe(iso(despues(1)));
  });

  it("novedades: máximo 500, sin partir un mismo instante de recepción", () => {
    const a = preparar();
    const s = sesion(activar(a, "tens1@ensayo.cl"));
    const lote = (n: number, p: string) => Array.from({ length: n }, (_, i) => registro({ id: p + String(i).padStart(4, "0") }));
    sincronizar(a, s, lote(300, "a"), despues(1));
    sincronizar(a, s, lote(300, "b"), despues(2));
    const r = sincronizar(a, s, [], despues(3));
    // 300 de despues(1) caben; los 300 de despues(2) no caben enteros → quedan para la próxima.
    expect((r["novedades"] as Fila[]).length).toBe(300);
    expect(r["hasta"]).toBe(iso(despues(1)));
    const r2 = sincronizar(a, s, [], despues(4), r["hasta"] as string);
    expect((r2["novedades"] as Fila[]).length).toBe(300);
  });
});

describe("censo y archivo", () => {
  it("censo con forma inesperada → no se toca la copia", () => {
    const a = preparar();
    const antes = JSON.stringify(a.hojas["CENSO"]);
    expect(L.tensRefrescarCenso(a, despues(1), [{ cama: 1 }])).toEqual({ ok: false, error: "FORMATO_CENSO" });
    expect(L.tensRefrescarCenso(a, despues(1), "nada")).toEqual({ ok: false, error: "FORMATO_CENSO" });
    expect(JSON.stringify(a.hojas["CENSO"])).toBe(antes);
    expect(a.props["CENSO_EN"]).toBe(iso(AHORA));
  });

  it("tensArchivar mueve solo registros de pacientes fuera del censo hace más de 7 días", () => {
    const t0 = new Date(2026, 10, 20, 10, 0);
    const a = preparar(t0);
    const s = sesion(activar(a, "tens1@ensayo.cl", PIN, t0));
    sincronizar(a, s, [
      registro({ id: "h1", pid: "pid-01", horaControl: iso(hace(10, t0)) }),
      registro({ id: "h2", pid: "pid-02", horaControl: iso(hace(10, t0)) }),
      registro({ id: "h3", pid: "pid-03", horaControl: iso(hace(10, t0)) })
    ], t0);
    // pid-02 sale del censo el 20-nov; pid-03 sale el 5-dic; pid-01 sigue hospitalizado.
    L.tensRefrescarCenso(a, t0, filasCenso(["pid-01", "pid-03"]));
    L.tensRefrescarCenso(a, new Date(2026, 11, 4, 10, 0), filasCenso(["pid-01", "pid-03"]));
    L.tensRefrescarCenso(a, new Date(2026, 11, 5, 10, 0), filasCenso(["pid-01"]));
    const r = L.tensArchivar(a, AHORA);
    expect(r).toMatchObject({ ok: true, movidos: 1 });
    expect(a.hojas["REGISTROS"]!.map((f) => f["id"])).toEqual(["h1", "h3"]);
    expect(a.hojas["ARCHIVO"]!.map((f) => f["id"])).toEqual(["h2"]);
  });

  it("tensColumnas define las nueve hojas", () => {
    expect(Object.keys(L.tensColumnas()).sort()).toEqual(
      ["ARCHIVO", "AUDITORIA", "CENSO", "CENSO_ENSAYO", "CONFIG", "DOTACION", "PERTENENCIAS", "REGISTROS", "SESIONES"]
    );
  });
});

describe("tensTotales = totales del núcleo", () => {
  it("da lo mismo para 12 registros con correcciones y anulaciones", () => {
    const at = (d: number, h: number, m = 0) => iso(new Date(2026, 11, d, h, m));
    const paciente: PacienteTens = {
      pid: "pid-01", cama: 1, ingreso: at(6, 14), sexo: "F", rangoEdad: "60–64", ocupando: true, vistoEn: at(8, 10)
    };
    const r = (p: Partial<RegistroTens> & { id: string }) => registro(p) as unknown as RegistroTens;
    const regs: RegistroTens[] = [
      r({ id: "01", horaControl: at(8, 9), ml: 100, recibidoEn: at(8, 9, 5) }),
      r({ id: "02", horaControl: at(8, 9, 30), ml: 200, recibidoEn: at(8, 9, 35) }),
      r({ id: "03", horaControl: at(8, 9, 40), ml: 350, recibidoEn: at(8, 9, 45) }),
      // Corrección de 350 a 150 y luego una segunda corrección en cadena a 120.
      r({ id: "04", horaControl: at(8, 9, 40), ml: 150, corrige: "03", recibidoEn: at(8, 9, 50) }),
      r({ id: "05", horaControl: at(8, 9, 40), ml: 120, corrige: "04", recibidoEn: at(8, 9, 55) }),
      // Dos correcciones rivales de 02: vale la de recibidoEn mayor (250).
      r({ id: "06", horaControl: at(8, 9, 30), ml: 250, corrige: "02", recibidoEn: at(8, 9, 58) }),
      r({ id: "07", horaControl: at(8, 9, 30), ml: 180, corrige: "02", recibidoEn: at(8, 9, 57) }),
      // Anulación de un vómito.
      r({ id: "08", horaControl: at(8, 8, 30), clase: "VOMITO", ml: 80, recibidoEn: at(8, 8, 35) }),
      r({ id: "09", horaControl: at(8, 8, 30), clase: "VOMITO", ml: 80, corrige: "08", anulado: true, motivo: "duplicado", recibidoEn: at(8, 8, 40) }),
      // Deposición sin medir, pérdida de la noche anterior (07:50) y una anterior al ingreso.
      r({ id: "10", horaControl: at(8, 9, 10), clase: "DEPOSICION", ml: null, noMedida: "abundante", recibidoEn: null }),
      r({ id: "11", horaControl: at(8, 7, 50), clase: "DRENAJE", ml: 60, recibidoEn: at(8, 8, 10) }),
      r({ id: "12", horaControl: at(6, 10), ml: 500, recibidoEn: at(6, 10, 5) })
    ];
    const ahora = new Date(2026, 11, 8, 10, 0);
    const esperado = totales(regs, paciente, ahora, CONFIG_POR_DEFECTO);
    expect(L.tensTotales(regs, paciente, ahora, CONFIG_POR_DEFECTO)).toEqual(JSON.parse(JSON.stringify(esperado)));
    // Comprobación a mano: turno = 100 + 250 + 120 = 470; ingreso suma además el drenaje de las 07:50.
    expect(esperado.turno.ml).toBe(470);
    expect(esperado.ingreso.ml).toBe(530);
    expect(esperado.turno.sinMedir.DEPOSICION).toBe(1);
    // Y a otra hora (noche) y con otras horas de turno.
    for (const [h, c] of [[3, CONFIG_POR_DEFECTO], [8, { ...CONFIG_POR_DEFECTO, horaDia: 9, horaNoche: 21 }]] as const) {
      const t = new Date(2026, 11, 9, h, 0);
      expect(L.tensTotales(regs, paciente, t, c)).toEqual(JSON.parse(JSON.stringify(totales(regs, paciente, t, c))));
    }
  });
});

describe("pertenencias (R27–R35)", () => {
  type Pert = Record<string, unknown>;
  let n = 0;
  const version = (previo: string | null, texto: string, p: Pert = {}): Pert => ({
    id: `p-${++n}`, pid: "pid-01", cama: 1, tipo: "VERSION", texto, entrega: [], recibe: null, anticipada: false,
    previo, escritoEn: iso(hace(5)), ...p
  });
  const entrega = (previo: string | null, items: { item: string; entregado: boolean; a?: string }[], p: Pert = {}): Pert => ({
    id: `p-${++n}`, pid: "pid-01", cama: 1, tipo: "ENTREGA", texto: "", entrega: items.map((x) => ({ a: "", ...x })),
    recibe: "hija", anticipada: false, previo, escritoEn: iso(hace(1)), ...p
  });
  function pert(a: Almacen, s: string, filas: Pert[], ahora = AHORA) {
    const r = pedir(a, { accion: "sincronizar", sesion: s, registros: [], desde: "", pertenencias: filas }, ahora);
    expect(r).toMatchObject({ ok: true });
    return (r as Record<string, unknown>)["pertenencias"] as {
      aceptados: string[]; rechazados: { id: string; motivo: string }[]; filas: Pert[];
    };
  }
  function dos() {
    const a = preparar();
    return { a, s1: sesion(activar(a, "tens1@ensayo.cl")), s2: sesion(activar(a, "tens2@ensayo.cl")) };
  }

  it("sin el campo pertenencias la respuesta no cambia (teléfono viejo, paridad con Django)", () => {
    const { a, s1 } = dos();
    const r = sincronizar(a, s1, []);
    expect(r).not.toHaveProperty("pertenencias");
  });

  it("dos versiones quedan en el historial con número, autor (nombre de DOTACION) y sin correo hacia el teléfono", () => {
    const { a, s1, s2 } = dos();
    const v1 = version(null, "Celular negro\nAnillo dorado");
    expect(pert(a, s1, [v1]).aceptados).toEqual([v1["id"]]);
    const v2 = version(v1["id"] as string, "Celular negro\nAnillo dorado\nLentes");
    const r = pert(a, s2, [v2]);
    expect(r.aceptados).toEqual([v2["id"]]);
    expect(r.filas.map((f) => [f["version"], f["autor"], f["tipo"]])).toEqual([[1, "TENS Uno", "VERSION"], [2, "TENS Dos", "VERSION"]]);
    expect(llaves(r.filas).has("correo")).toBe(false);
    expect(a.hojas["PERTENENCIAS"]!.map((f) => f["correo"])).toEqual(["tens1@ensayo.cl", "tens2@ensayo.cl"]);
    expect(a.hojas["AUDITORIA"]!.filter((x) => String(x["accion"]).startsWith("pertenencias")).length).toBe(2);
    // Reenviar no duplica.
    expect(pert(a, s2, [v2]).aceptados).toEqual([v2["id"]]);
    expect(a.hojas["PERTENENCIAS"]!.length).toBe(2);
  });

  it("si otra persona guardó antes, la versión basada en la anterior se rechaza con VERSION (y la que venía detrás también)", () => {
    const { a, s1, s2 } = dos();
    const v1 = version(null, "Reloj");
    pert(a, s1, [v1]);
    const otra = version(v1["id"] as string, "Reloj\nBilletera");
    pert(a, s2, [otra]);
    const mia = version(v1["id"] as string, "Reloj\nAudífonos");
    const detras = version(mia["id"] as string, "Reloj\nAudífonos\nCargador");
    const r = pert(a, s1, [mia, detras]);
    expect(r.rechazados).toEqual([{ id: mia["id"], motivo: "VERSION" }, { id: detras["id"], motivo: "VERSION" }]);
  });

  it("rechaza un RUT (con y sin puntos, con K) y lo largo; no rechaza cantidades ni modelos", () => {
    const { a, s1 } = dos();
    for (const t of ["Carnet 12.345.678-5", "cédula 12345678-K", "doc 9876543k", "rut 7.654.321 - 1"]) {
      expect(L.tensPareceRut(t)).toBe(true);
      expect(pert(a, s1, [version(null, t)]).rechazados[0]!.motivo).toBe("RUT");
    }
    for (const t of ["$20.000 en efectivo", "Samsung A54", "2 anillos", "Prótesis dental superior", "tel 9 1234 5678"]) {
      expect(L.tensPareceRut(t)).toBe(false);
    }
    expect(pert(a, s1, [version(null, "x".repeat(2001))]).rechazados[0]!.motivo).toBe("LARGO");
    expect(a.hojas["PERTENENCIAS"] ?? []).toEqual([]);
  });

  it("paciente en el censo: la entrega exige «sale hoy»; fuera del censo se entrega y la lista queda cerrada", () => {
    const { a, s1 } = dos();
    const v1 = version(null, "- Celular\n• Anillo\n\nRopa");
    pert(a, s1, [v1]);
    const items = [{ item: "Celular", entregado: true }, { item: "Anillo", entregado: false }, { item: "Ropa", entregado: true, a: "servicio de destino" }];
    expect(pert(a, s1, [entrega(v1["id"] as string, items)]).rechazados[0]!.motivo).toBe("EN_CENSO");
    // Lista distinta a la vigente → rechazo.
    expect(pert(a, s1, [entrega(v1["id"] as string, items.slice(0, 2), { anticipada: true })]).rechazados[0]!.motivo).toBe("LISTA_DISTINTA");
    // Egresa pid-01.
    const despues1 = despues(60);
    expect(L.tensRefrescarCenso(a, despues1, filasCenso(["pid-02", "pid-03"]).map((f, i) => ({ ...f, cama: i + 2 }))).ok).toBe(true);
    // Una versión escrita después de la salida ya no entra.
    expect(pert(a, s1, [version(v1["id"] as string, "Celular", { escritoEn: iso(despues(61)) })], despues(62)).rechazados[0]!.motivo).toBe("EGRESADO");
    const e = entrega(v1["id"] as string, items, { escritoEn: iso(despues(61)) });
    const r = pert(a, s1, [e], despues(62));
    expect(r.aceptados).toEqual([e["id"]]);
    const fila = r.filas.find((f) => f["id"] === e["id"])!;
    expect(fila).toMatchObject({ tipo: "ENTREGA", version: 2, cerrada: true, recibe: "hija", anticipada: false });
    expect(fila["entrega"]).toEqual([
      { item: "Celular", entregado: true, a: "hija" },
      { item: "Anillo", entregado: false, a: "" },
      { item: "Ropa", entregado: true, a: "servicio de destino" }
    ]);
    // Cerrada: ni versiones ni otra entrega.
    expect(pert(a, s1, [version(e["id"] as string, "Otra cosa", { escritoEn: iso(despues(1)) })], despues(63)).rechazados[0]!.motivo).toBe("CERRADA");
  });

  it("entrega anticipada (sale hoy) con el paciente en el censo; recibe con RUT se rechaza", () => {
    const { a, s1 } = dos();
    const v1 = version(null, "Bastón");
    pert(a, s1, [v1]);
    expect(pert(a, s1, [entrega(v1["id"] as string, [{ item: "Bastón", entregado: true }], { recibe: "12.345.678-5", anticipada: true })]).rechazados[0]!.motivo).toBe("RUT");
    const r = pert(a, s1, [entrega(v1["id"] as string, [{ item: "Bastón", entregado: true }], { anticipada: true })]);
    expect(r.rechazados).toEqual([]);
    expect(r.filas.at(-1)).toMatchObject({ anticipada: true, cerrada: true });
  });

  it("paciente desconocido → PACIENTE; escritura apagada → SOLO_LECTURA", () => {
    const { a, s1 } = dos();
    expect(pert(a, s1, [version(null, "Reloj", { pid: "pid-99" })]).rechazados[0]!.motivo).toBe("PACIENTE");
    a.reemplazar("CONFIG", [{ clave: "escritura", valor: "false" }]);
    expect(pedir(a, { accion: "sincronizar", sesion: s1, registros: [], desde: "", pertenencias: [version(null, "Reloj")] })).toEqual({ ok: false, error: "SOLO_LECTURA" });
  });

  it("RUT e ítems: Logica.gs dice lo mismo que el núcleo de la app", () => {
    const textos = ["12.345.678-5", "a 12345678-k b", "1.234.567-8", "123456789", "N° serie 4455-1", "$1.250.000", "- uno\n * dos\n\n•tres\n  · cuatro  ", "", "\r\nx\r\n"];
    for (const t of textos) {
      expect(L.tensPareceRut(t)).toBe(pareceRut(t));
      expect(L.tensItemsDeTexto(t)).toEqual(itemsDeTexto(t));
    }
  });
});
