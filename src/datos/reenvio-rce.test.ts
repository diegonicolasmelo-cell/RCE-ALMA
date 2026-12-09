import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";

/** Carga Codigo.gs con un Google de mentira: hojas en memoria, propiedades y UrlFetchApp. */
function servidorKaptus(props: Record<string, string>, rce: (cuerpo: Record<string, unknown>) => { code: number; body?: unknown }, usuarios?: unknown[][]) {
  const hojas: Record<string, unknown[][]> = {};
  if (usuarios) hojas["usuarios"] = [["correo", "sal", "hashPin", "nombre", "turno", "rol", "museo"], ...usuarios];
  const hoja = (nombre: string) => ({
    getLastRow: () => hojas[nombre]!.length,
    getDataRange: () => ({ getValues: () => hojas[nombre]!.map((f) => f.slice()) }),
    appendRow: (f: unknown[]) => { hojas[nombre]!.push(f); },
    setFrozenRows: () => {},
    getRange: (fila: number, col: number, n: number, m: number) => ({
      getValues: () => hojas[nombre]!.slice(fila - 1, fila - 1 + n).map((f) => f.slice(col - 1, col - 1 + m)),
      setValues: (v: unknown[][]) => { v.forEach((f, i) => { hojas[nombre]![fila - 1 + i] = f; }); }
    }),
    deleteRows: (desde: number, cuantas: number) => { hojas[nombre]!.splice(desde - 1, cuantas); }
  });
  for (const n of ["episodios", "controles", "eventos", "apk", "auditoria"]) hojas[n] = [["id", "episodioId", "registradoEn", "json"]];
  const llamadas: Record<string, unknown>[] = [];
  const g = {
    PropertiesService: { getScriptProperties: () => ({ getProperty: (k: string) => props[k] ?? null, setProperty: () => {} }) },
    SpreadsheetApp: { getActiveSpreadsheet: () => ({
      getSheetByName: (n: string) => (hojas[n] ? hoja(n) : null),
      insertSheet: (n: string) => { hojas[n] = []; return hoja(n); }
    }) },
    LockService: { getScriptLock: () => ({ tryLock: () => true, releaseLock: () => {} }) },
    UrlFetchApp: { fetch: (_url: string, o: { payload: string }) => {
      const cuerpo = JSON.parse(o.payload) as Record<string, unknown>;
      llamadas.push(cuerpo);
      const r = rce(cuerpo);
      // El RCE real nombra lo que recibió; un {ok:true} pelado del simulador se completa igual que el real.
      let b = (r.body ?? {}) as Record<string, unknown>;
      if (b["ok"] === true && !("recibidos" in b) && Array.isArray(cuerpo["items"])) b = { ...b, recibidos: (cuerpo["items"] as { id: string }[]).map((i) => i.id) };
      return { getResponseCode: () => r.code, getContentText: () => JSON.stringify(b) };
    } },
    Logger: { log: () => {} }, Utilities: {}, ContentService: {}, HtmlService: {}
  };
  const codigo = readFileSync("backend/apps-script/Codigo.gs", "utf8");
  const fn = new Function(...Object.keys(g), `${codigo}\nreturn { sincronizar, historiasDesdeRce, inventarioDesdeRce, ingresoHaciaRce, egresoHaciaRce, examenesDesdeRce };`) as (...a: unknown[]) => { examenesDesdeRce: (pid: unknown) => Record<string, unknown>; egresoHaciaRce: (correo: string, cama: unknown, pid: unknown, destino: string) => Record<string, unknown>; sincronizar: (c: unknown) => Record<string, unknown>; historiasDesdeRce: (c: unknown) => Record<string, unknown>; inventarioDesdeRce: () => Record<string, unknown>; ingresoHaciaRce: (correo: string, d: unknown) => Record<string, unknown> };
  return { ...fn(...Object.values(g)), hojas, llamadas };
}

const item = (id: string) => ({ id, tipo: "CONTROL", cama: 3, horaToma: "2026-11-22 09:10", autor: "kine@demo", datos: { KAP_FC: 90 } });
const lote = (ids: string[]) => ({ episodios: [], controles: [], eventos: [], apk: [], paraRce: ids.map(item) });

describe("RCE by Kaptus: el servidor de Kaptus reenvía al RCE al tiro", () => {
  it("sin RCE_URL ni RCE_TOKEN el enlace está apagado y no se llama a nadie", () => {
    const s = servidorKaptus({}, () => ({ code: 200 }));
    expect(s.sincronizar(lote(["a"])).rce).toEqual({ estado: "apagado" });
    expect(s.llamadas).toHaveLength(0);
  });

  it("con el enlace encendido manda los items con la llave del RCE, que no viaja nunca al teléfono", () => {
    const s = servidorKaptus({ RCE_URL: "https://rce/exec", RCE_TOKEN: "LLAVE" }, () => ({ code: 200, body: { ok: true } }));
    expect(s.sincronizar(lote(["a", "b"]))).toMatchObject({ ok: true, rce: { estado: "entregado", enviados: 2 } });
    expect(s.llamadas[0]).toMatchObject({ accion: "desdeKaptus", token: "LLAVE" });
    expect((s.llamadas[0]!["items"] as unknown[]).length).toBe(2);
  });

  it("si el RCE no contesta, el guardado igual sale bien y lo enviado espera; sale con la próxima sincronía", () => {
    let caido = true;
    const s = servidorKaptus({ RCE_URL: "https://rce/exec", RCE_TOKEN: "LLAVE" }, () => (caido ? { code: 500 } : { code: 200, body: { ok: true } }));
    expect(s.sincronizar(lote(["a"]))).toMatchObject({ ok: true, rce: { estado: "en_espera", pendientes: 1 } });
    expect(s.hojas["pendientes_rce"]).toHaveLength(2);
    caido = false;
    expect(s.sincronizar(lote(["b"]))).toMatchObject({ rce: { estado: "entregado", enviados: 2 } });
    expect(s.hojas["pendientes_rce"]).toHaveLength(1);
  });

  it("respuesta incompleta: lo que el RCE no nombró queda esperando (revisión externa, 28-nov-2026)", () => {
    const s = servidorKaptus({ RCE_URL: "https://rce/exec", RCE_TOKEN: "LLAVE" }, () => ({ code: 200, body: { ok: true, recibidos: ["a"], rechazados: [] } }));
    s.sincronizar(lote(["a", "b"]));
    expect(s.hojas["pendientes_rce"]?.slice(1).map((f) => f[0])).toEqual(["b"]);
  });
  it("nunca manda más de 200 en un envío: el 201 espera y sale después", () => {
    const enviados: number[] = [];
    const s = servidorKaptus({ RCE_URL: "https://rce/exec", RCE_TOKEN: "LLAVE" }, (c) => { enviados.push((c["items"] as unknown[]).length); return { code: 200, body: { ok: true } }; });
    s.sincronizar(lote(Array.from({ length: 201 }, (_, i) => `x${i}`)));
    expect(enviados).toEqual([200]);
    expect(s.hojas["pendientes_rce"]?.slice(1).map((f) => f[0])).toEqual(["x200"]);
    s.sincronizar(lote([]));
    expect(s.hojas["pendientes_rce"]).toHaveLength(1);
  });
  it("un item con nombre o RUT se rechaza entero, como el resto del lote", () => {
    const s = servidorKaptus({ RCE_URL: "https://rce/exec", RCE_TOKEN: "LLAVE" }, () => ({ code: 200, body: { ok: true } }));
    const malo = { ...lote([]), paraRce: [{ ...item("x"), datos: { nombre: "X" } }] };
    expect(s.sincronizar(malo)).toMatchObject({ ok: false, error: "PAYLOAD_CON_IDENTIDAD" });
    expect(s.llamadas).toHaveLength(0);
  });
});

describe("inventario de equipos del RCE para la sala en 8 bits (25-nov-2026)", () => {
  it("pide el inventario con la llave y devuelve solo nombre, tipo y ubicación", () => {
    const s = servidorKaptus({ RCE_URL: "https://rce/exec", RCE_TOKEN: "LLAVE" }, () => ({ code: 200, body: { ok: true, equipos: [
      { nombre: "Mek 12", categoria: "VM", ubicacion: "CAMA", cama: 3, enUso: true, estado: "Operativo", extra: "x" }
    ] } }));
    const r = s.inventarioDesdeRce();
    expect(s.llamadas[0]).toMatchObject({ accion: "inventarioEquipos", token: "LLAVE" });
    expect(r).toEqual({ ok: true, equipos: [{ nombre: "Mek 12", categoria: "VM", ubicacion: "CAMA", cama: 3, enUso: true, estado: "Operativo", detalle: "", serie: "", marca: "", modelo: "" }] });
  });
  it("sin enlace no llama a nadie", () => {
    const s = servidorKaptus({}, () => ({ code: 200 }));
    expect(s.inventarioDesdeRce()).toEqual({ ok: true, equipos: [], estado: "apagado" });
    expect(s.llamadas).toHaveLength(0);
  });
});

describe("historias de la entrega: se piden al RCE y no se guardan", () => {
  it("si el RCE contesta con un error, el motivo llega al teléfono (no un «sin respuesta» genérico)", () => {
    const s = servidorKaptus({ RCE_URL: "https://rce/exec", RCE_TOKEN: "LLAVE" }, () => ({ code: 200, body: { ok: false, error: "ENLACE_APAGADO" } }));
    expect(s.historiasDesdeRce([3])).toEqual({ ok: false, error: "RCE_ENLACE_APAGADO" });
  });
  it("el pendiente y el plan del RCE viajan aunque no haya historia escrita", () => {
    const s = servidorKaptus({ RCE_URL: "https://rce/exec", RCE_TOKEN: "LLAVE" }, () => ({ code: 200, body: { ok: true, historias: [
      { cama: 5, texto: "", firma: "", fecha: "", pendientes: ["Rx control 18:00"], plan: "Progresar PS" }
    ] } }));
    expect(s.historiasDesdeRce([5])).toEqual({ ok: true, historias: [{ cama: 5, texto: "", firma: "", fecha: "", pendientes: ["Rx control 18:00"], plan: "Progresar PS" }] });
  });
  it("sin enlace no se llama a nadie", () => {
    const s = servidorKaptus({}, () => ({ code: 200 }));
    expect(s.historiasDesdeRce([3])).toEqual({ ok: true, historias: [], estado: "apagado" });
    expect(s.llamadas).toHaveLength(0);
  });
  it("pide las camas al RCE, devuelve las historias y descarta un texto con RUT; no escribe ninguna hoja", () => {
    const s = servidorKaptus({ RCE_URL: "https://rce/exec", RCE_TOKEN: "LLAVE" }, () => ({ code: 200, body: { ok: true, historias: [
      { cama: 3, texto: "Paciente de 64 años, neumonía grave.", firma: "MCC", fecha: "2026-11-17" },
      { cama: 4, texto: "RUT 12.345.678-9 colado", firma: "DMV", fecha: "2026-11-18" }
    ] } }));
    const antes = JSON.stringify(s.hojas);
    const r = s.historiasDesdeRce([3, 4, "x", 99]);
    expect(s.llamadas[0]).toMatchObject({ accion: "historiasEntrega", token: "LLAVE", camas: [3, 4] });
    expect(r).toEqual({ ok: true, historias: [{ cama: 3, texto: "Paciente de 64 años, neumonía grave.", firma: "MCC", fecha: "2026-11-17", pendientes: [], plan: "" }] });
    expect(JSON.stringify(s.hojas)).toBe(antes);
  });

  it("perfil médico (6-dic-2026): guarda su historia y sus tres escalas; nada más. Y la kinesiología no puede registrarlas", () => {
    const usuarios = [["medico@demo.cl", "", "", "Dra. Prueba", "", "MEDICO", ""], ["kine@demo.cl", "", "", "Klgo. Prueba", "T1", "", ""]];
    const s = servidorKaptus({ RCE_URL: "https://rce/exec", RCE_TOKEN: "LLAVE" }, () => ({ code: 200, body: { ok: true, recibidos: [], rechazados: [] } }), usuarios);
    const ev = (id: string, autor: string, extra: Record<string, unknown>) => ({ id, episodioId: "e1", rutAutor: autor, registradoEn: "2026-12-08T10:00:00.000Z", ...extra });
    const lote1 = { episodios: [], controles: [], apk: [], paraRce: [], eventos: [ev("h1", "medico@demo.cl", { tipo: "HISTORIA_MEDICA", texto: "Ingresa por shock séptico." }), ev("a1", "medico@demo.cl", { tipo: "EVALUACION_PUNTUAL", escala: "APACHE_II", valores: {}, total: 18 })] };
    expect(s.sincronizar(lote1)).toMatchObject({ ok: true });
    expect(s.sincronizar({ ...lote1, eventos: [ev("x1", "medico@demo.cl", { tipo: "TERAPIA_FISICA" })] })).toMatchObject({ ok: false, error: "SOLO_LECTURA" });
    expect(s.sincronizar({ ...lote1, eventos: [ev("x2", "medico@demo.cl", { tipo: "EVALUACION_PUNTUAL", escala: "MRC_SS" })] })).toMatchObject({ ok: false, error: "SOLO_LECTURA" });
    expect(s.sincronizar({ ...lote1, eventos: [ev("k1", "kine@demo.cl", { tipo: "EVALUACION_PUNTUAL", escala: "SOFA" })] })).toMatchObject({ ok: false, error: "SOLO_MEDICO" });
    expect(s.sincronizar({ ...lote1, eventos: [ev("k2", "kine@demo.cl", { tipo: "HISTORIA_MEDICA", texto: "x" })] })).toMatchObject({ ok: false, error: "SOLO_MEDICO" });
    // Un Charlson de la kinesiología anterior al cambio sigue subiendo (no se traba la cola de nadie).
    expect(s.sincronizar({ ...lote1, eventos: [{ ...ev("k3", "kine@demo.cl", { tipo: "EVALUACION_PUNTUAL", escala: "CHARLSON" }), registradoEn: "2026-12-01T10:00:00.000Z" }] })).toMatchObject({ ok: true });
  });

  it("perfil Supervisión (9-dic-2026): mira el registro pero no sube nada clínico, ni la historia ni las escalas del médico", () => {
    const usuarios = [["jefatura@demo.cl", "", "", "Jefatura UCIA", "", "SUPERVISION", ""], ["kine@demo.cl", "", "", "Klgo. Prueba", "T1", "", ""]];
    const s = servidorKaptus({ RCE_URL: "https://rce/exec", RCE_TOKEN: "LLAVE" }, () => ({ code: 200, body: { ok: true, recibidos: [], rechazados: [] } }), usuarios);
    const ev = (id: string, autor: string, extra: Record<string, unknown>) => ({ id, episodioId: "e1", rutAutor: autor, registradoEn: "2026-12-09T10:00:00.000Z", ...extra });
    const vacio = { episodios: [], controles: [], apk: [], paraRce: [], eventos: [] };
    expect(s.sincronizar({ ...vacio, eventos: [ev("s1", "jefatura@demo.cl", { tipo: "HISTORIA_MEDICA", texto: "x" })] })).toMatchObject({ ok: false, error: "SOLO_LECTURA" });
    expect(s.sincronizar({ ...vacio, eventos: [ev("s2", "jefatura@demo.cl", { tipo: "EVALUACION_PUNTUAL", escala: "APACHE_II" })] })).toMatchObject({ ok: false, error: "SOLO_LECTURA" });
    expect(s.sincronizar({ ...vacio, eventos: [ev("s3", "jefatura@demo.cl", { tipo: "AUTOEXTUBACION" })] })).toMatchObject({ ok: false, error: "SOLO_LECTURA" });
    expect(s.sincronizar({ ...vacio, controles: [{ id: "c1", episodioId: "e1", rutAutor: "jefatura@demo.cl", registradoEn: "2026-12-09T10:00:00.000Z" }] })).toMatchObject({ ok: false, error: "SOLO_LECTURA" });
    expect(s.sincronizar({ ...vacio, paraRce: [{ id: "p1", autor: "jefatura@demo.cl", evento: "EVALUACION" }] })).toMatchObject({ ok: false, error: "SOLO_LECTURA" });
    // La kinesiología sigue subiendo lo suyo con Supervisión en la dotación.
    expect(s.sincronizar({ ...vacio, eventos: [ev("k9", "kine@demo.cl", { tipo: "TERAPIA_FISICA" })] })).toMatchObject({ ok: true });
  });

  it("exámenes (6-dic-2026): se piden al RCE por episodio, sin guardarse aquí", () => {
    const s = servidorKaptus({ RCE_URL: "https://rce/exec", RCE_TOKEN: "LLAVE" }, () => ({ code: 200, body: { ok: true, tomas: [
      { fecha: "2026-12-05", hora: "04:10", origen: "lab", v: { ph: 7.31, pao2: 80, hb: 9.1 } }, { fecha: "malo", v: { ph: 7 } }] } }));
    const antes = JSON.stringify(s.hojas);
    expect(s.examenesDesdeRce("<script>")).toEqual({ ok: false, error: "SIN_VINCULO" });
    const r = s.examenesDesdeRce("abcd-1234-efgh");
    expect(s.llamadas.at(-1)).toMatchObject({ accion: "examenesKaptus", token: "LLAVE", pid: "abcd-1234-efgh" });
    expect(r).toEqual({ ok: true, tomas: [{ fecha: "2026-12-05", hora: "04:10", origen: "lab", v: { ph: 7.31, pao2: 80, hb: 9.1 } }] });
    expect(JSON.stringify(s.hojas)).toBe(antes);
  });

  it("Médico UCI: lo que firma un médico no se guarda (solo lectura), y no se reenvía al RCE", () => {
    const s = servidorKaptus({ RCE_URL: "https://rce/exec", RCE_TOKEN: "LLAVE" }, () => ({ code: 200, body: { ok: true } }),
      [["medico@demo.cl", "", "", "Dra. Prueba", "", "MEDICO", ""], ["kine@demo", "", "", "Klgo. Prueba", "T1", "", ""]]);
    const delMedico = { episodios: [], controles: [{ id: "c1", episodioId: "e1", rutAutor: "medico@demo.cl" }], eventos: [], apk: [], paraRce: [] };
    expect(s.sincronizar(delMedico)).toMatchObject({ ok: false, error: "SOLO_LECTURA" });
    expect(s.llamadas).toHaveLength(0);
    expect(s.sincronizar(lote(["a"]))).toMatchObject({ ok: true });
  });

  it("un RUT escondido en el nombre nunca pasa (y sin guardarse en Kaptus)", () => {
    const s = servidorKaptus({ RCE_URL: "https://rce/exec", RCE_TOKEN: "LLAVE" }, () => ({ code: 200, body: { ok: true, historias: [],
      pacientes: [{ cama: 3, nombre: "Paciente Prueba", edad: 71 }, { cama: 4, nombre: "12.345.678-5", edad: 50 }] } }));
    const r = s.historiasDesdeRce([3, 4]);
    expect(r["pacientes"]).toEqual([{ cama: 3, nombre: "Paciente Prueba", edad: 71 }]);
    expect(Object.keys(s.hojas)).not.toContain("pacientes");
  });
  it("el RUT pasa solo en su campo y con forma de RUT, junto a las direcciones de Synapse y cobas (28-nov-2026)", () => {
    const s = servidorKaptus({ RCE_URL: "https://rce/exec", RCE_TOKEN: "LLAVE" }, () => ({ code: 200, body: { ok: true, historias: [],
      pacientes: [{ cama: 3, nombre: "Paciente Prueba", edad: 71, rut: "11.111.111-1" }, { cama: 4, nombre: "", edad: null, rut: "no es rut" }, { cama: 5, nombre: "", edad: null, rut: "22222222-2" }],
      enlaces: { synapse: "https://visor.ejemplo/", lis: "javascript:alert(1)" } } }));
    const r = s.historiasDesdeRce([3, 4, 5]);
    expect(r["pacientes"]).toEqual([{ cama: 3, nombre: "Paciente Prueba", edad: 71, rut: "11.111.111-1" }, { cama: 5, nombre: "", edad: null, rut: "22222222-2" }]);
    expect(r["enlaces"]).toEqual({ synapse: "https://visor.ejemplo/", lis: "" });
    expect(Object.keys(s.hojas)).not.toContain("pacientes");
  });
  it("ingreso desde el celular (28-nov-2026): pasa al RCE sin guardarse en Kaptus; RUT malo y médico no pasan", () => {
    const usuarios = [["kine@demo.cl", "", "", "Kine Demo", "", "KINE", ""], ["medico@demo.cl", "", "", "Medico Demo", "", "MEDICO", ""]];
    const s = servidorKaptus({ RCE_URL: "https://rce/exec", RCE_TOKEN: "LLAVE" }, () => ({ code: 200, body: { ok: true, estado: "ingresado", paciente: { nombre: "Paciente Prueba", edad: 64, rut: "11111111-1" }, avisos: [] } }), usuarios);
    const antes = JSON.stringify(s.hojas);
    const r = s.ingresoHaciaRce("kine@demo.cl", { cama: 11, via: "TOT", soporte: "VM", sexo: "F", talla: 160, edad: 64, nombre: "Paciente Prueba", rut: "11.111.111-1" });
    expect(r).toMatchObject({ ok: true, estado: "ingresado", paciente: { cama: 11, nombre: "Paciente Prueba", rut: "11111111-1" } });
    expect(s.llamadas[0]).toMatchObject({ accion: "ingresoKaptus", token: "LLAVE", cama: 11, rut: "11.111.111-1" });
    expect(JSON.stringify(s.hojas)).toBe(antes);
    expect(s.ingresoHaciaRce("kine@demo.cl", { cama: 11, rut: "no es rut" })).toEqual({ ok: false, error: "RUT_INVALIDO" });
    expect(s.ingresoHaciaRce("medico@demo.cl", { cama: 11, nombre: "X" })).toEqual({ ok: false, error: "SOLO_LECTURA" });
    expect(s.llamadas).toHaveLength(1);
  });
  it("censo y alta (28-nov-2026): el censo pasa sin identidad; el alta va con el episodio y el médico no la da", () => {
    const usuarios = [["kine@demo.cl", "", "", "Kine Demo", "", "KINE", ""], ["medico@demo.cl", "", "", "Medico Demo", "", "MEDICO", ""]];
    const s = servidorKaptus({ RCE_URL: "https://rce/exec", RCE_TOKEN: "LLAVE" }, (c) => ({ code: 200, body: c["accion"] === "egresoKaptus" ? { ok: true, estado: "egresado" } : { ok: true, historias: [],
      censo: [{ cama: 4, ocupada: true, pid: "abcd-1234-efgh", ingreso: "2026-11-28 08:00", va: "TOT", calibre: "7.5", cm: "22", vaDesde: "2026-11-28 08:00", sexo: "F", talla: 160, edad: 64, nombre: "NO DEBE PASAR", residente: "R2" },
        { cama: 5, ocupada: false }, { cama: 6, ocupada: true, pid: "<script>" }] } }), usuarios);
    const r = s.historiasDesdeRce([4, 5, 6]);
    expect(r["censo"]).toEqual([
      { cama: 4, ocupada: true, pid: "abcd-1234-efgh", ingreso: "2026-11-28 08:00", va: "TOT", calibre: "7.5", cm: "22", vaDesde: "2026-11-28 08:00", sexo: "F", talla: 160, edad: 64, filtros: { hme: "", tc: "", hepa: "" }, residente: "R2" },
      { cama: 5, ocupada: false }
    ]);
    expect(s.egresoHaciaRce("medico@demo.cl", 4, "abcd-1234-efgh", "Medicina")).toEqual({ ok: false, error: "SOLO_LECTURA" });
    expect(s.egresoHaciaRce("kine@demo.cl", 4, "", "Medicina")).toEqual({ ok: false, error: "SIN_VINCULO" });
    expect(s.egresoHaciaRce("kine@demo.cl", 4, "abcd-1234-efgh", "Medicina")).toEqual({ ok: true, estado: "egresado" });
    expect(s.llamadas.at(-1)).toMatchObject({ accion: "egresoKaptus", cama: 4, pid: "abcd-1234-efgh", destino: "Medicina" });
  });
});
