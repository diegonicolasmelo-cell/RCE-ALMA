/**
 * Censo real (P01): puente de solo lectura entre el RCE-KINE y el servicio de TENS.
 * Las respuestas y filas del RCE de abajo son FICTICIAS e imitan v2/svc_movil.gs (acción «historias»)
 * y la hoja CAMAS_ESTADO de v2/esquema.gs (RCE-KINE cc8b6a3).
 */
import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { almacenMemoria, cargarLogica, utilNode, type Fila } from "./cargar";

const L = cargarLogica();

const filasDe = (r: unknown): Fila[] => (r as { filas?: Fila[] }).filas ?? [];
function fila(r: unknown, i: number): Fila {
  const f = filasDe(r)[i];
  if (!f) throw new Error("falta la fila " + i);
  return f;
}

/** Desfase real de Chile continental en cada instante (Node trae la base de zonas horarias). */
const fmtChile = new Intl.DateTimeFormat("en-US", { timeZone: "America/Santiago", timeZoneName: "longOffset" });
function chile(ms: number): number {
  const z = fmtChile.formatToParts(new Date(ms)).find((p) => p.type === "timeZoneName")?.value ?? "";
  const m = /GMT([+-])(\d{2}):(\d{2})/.exec(z);
  return m ? (m[1] === "-" ? -1 : 1) * (Number(m[2]) * 60 + Number(m[3])) : 0;
}

const PID = (n: number) => `0000000${n}-aaaa-4bbb-8ccc-ddddeeeeffff`;

function ocupada(cama: number, extra: Fila = {}): Fila {
  return {
    cama, ocupada: true, pid: PID(cama), ingreso: "2026-12-05 09:30", va: "TOT", calibre: "7.5", cm: "22",
    vaDesde: "2026-12-05 10:00", sexo: cama % 2 ? "M" : "F", talla: 170, edad: 60 + cama,
    filtros: { hme: "", tc: "", hepa: "" }, ...extra
  };
}

/** Respuesta de «historias» para las camas 1..5: 1, 3 y 5 ocupadas; 2 y 4 vacías. */
function historias(extra: Fila = {}): Fila {
  return {
    ok: true,
    historias: [{ cama: 1, texto: "Historia ficticia", firma: "XYZ", fecha: "2026-12-06", pendientes: [], plan: "" }],
    censo: [ocupada(1), { cama: 2, ocupada: false }, ocupada(3), { cama: 4, ocupada: false }, ocupada(5)],
    ...extra
  };
}

const ENC = ["ID_CAMA", "OCUPADA", "STATUS_CAMA", "PATIENT_ID", "COD_PACIENTE", "NOMBRE", "EDAD", "SEXO",
  "DIAGNOSTICO", "FECHA_INGRESO", "RUT", "TS_INGRESO"];

/** Hoja CAMAS_ESTADO como la devuelve getValues: fila 1 título, fila 2 nombres, datos desde la 3. */
function hoja(encabezado = ENC): unknown[][] {
  const fila = (o: Record<string, unknown>) => encabezado.map((c) => o[c] ?? "");
  return [
    ["CAMAS_ESTADO"],
    encabezado,
    fila({ ID_CAMA: "1", OCUPADA: true, PATIENT_ID: PID(1), NOMBRE: "Nombre Ficticio", EDAD: 67, SEXO: "F",
      DIAGNOSTICO: "Dx ficticio", FECHA_INGRESO: "2026-12-07", RUT: "11.111.111-1", TS_INGRESO: "2026-12-07 03:15" }),
    fila({ ID_CAMA: "2", OCUPADA: false, STATUS_CAMA: "Libre" }),
    fila({ ID_CAMA: "3", OCUPADA: true, PATIENT_ID: "", NOMBRE: "" }),
    fila({ ID_CAMA: "4", OCUPADA: "TRUE", PATIENT_ID: PID(4), EDAD: 45, SEXO: "M", FECHA_INGRESO: "2026-07-15", TS_INGRESO: "" }),
    fila({ ID_CAMA: "19", OCUPADA: true, PATIENT_ID: PID(9), EDAD: 30, SEXO: "M", TS_INGRESO: "2026-12-01 10:00" })
  ];
}

describe("camino LLAVE: respuesta de «historias» del RCE", () => {
  it("3 camas ocupadas y 2 vacías → 3 filas con solo los campos permitidos", () => {
    const r = L.tensCensoDesdeHistorias(historias(), chile, [1, 2, 3, 4, 5]);
    expect(r.ok).toBe(true);
    const filas = filasDe(r);
    expect(filas.map((f) => f.cama)).toEqual([1, 3, 5]);
    for (const f of filas) expect(Object.keys(f).sort()).toEqual(["cama", "ingreso", "pid", "rangoEdad", "sexo"]);
  });

  it("con pacientes[] (nombre y RUT) ninguna fila los contiene", () => {
    const resp = historias({
      pacientes: [{ cama: 1, nombre: "Juana Ficticia Pérez", edad: 61, rut: "12.345.678-5", diagnostico: "Neumonía ficticia" }],
      enlaces: { synapse: "https://ejemplo.invalid/s", lis: "" }
    });
    const r = L.tensCensoDesdeHistorias(resp, chile);
    expect(r.ok).toBe(true);
    const json = JSON.stringify(r);
    for (const prohibido of ["nombre", "rut", "Juana Ficticia Pérez", "12.345.678-5", "diagnostico", "Neumonía", "Historia ficticia", "talla", "edad"]) {
      expect(json).not.toContain(prohibido);
    }
  });

  it("{ok:false, error:ENLACE_APAGADO} → ok:false (RCE_APAGADO); enlace apagado sin censo también", () => {
    expect(L.tensCensoDesdeHistorias({ ok: false, error: "ENLACE_APAGADO" }, chile)).toEqual({ ok: false, error: "RCE_APAGADO" });
    expect(L.tensCensoDesdeHistorias({ ok: false, error: "RCE_ENLACE_APAGADO" }, chile)).toEqual({ ok: false, error: "RCE_APAGADO" });
    expect(L.tensCensoDesdeHistorias({ ok: true, historias: [], estado: "apagado" }, chile)).toEqual({ ok: false, error: "RCE_APAGADO" });
    expect(L.tensCensoDesdeHistorias({ ok: false, error: "TOKEN_INVALIDO" }, chile)).toEqual({ ok: false, error: "SIN_ACCESO" });
    expect(L.tensCensoDesdeHistorias({ ok: true, historias: [] }, chile)).toEqual({ ok: false, error: "FORMATO_CENSO" });
  });

  it("una ocupada sin pid → ok:false y cero filas", () => {
    const resp = historias();
    delete fila({ filas: resp.censo }, 2).pid;
    const r = L.tensCensoDesdeHistorias(resp, chile);
    expect(r).toEqual({ ok: false, error: "FORMATO_CENSO" });
    expect("filas" in r).toBe(false);
  });

  it("una cama pedida que no vuelve (el RCE la omitió) → ok:false", () => {
    const resp = historias();
    (resp.censo as Fila[]).splice(2, 1);
    expect(L.tensCensoDesdeHistorias(resp, chile, [1, 2, 3, 4, 5]).ok).toBe(false);
  });

  it("varias respuestas (lotes de 20 camas) se juntan", () => {
    const a = { ok: true, historias: [], censo: [ocupada(1), { cama: 2, ocupada: false }] };
    const b = { ok: true, historias: [], censo: [ocupada(21)] };
    const r = L.tensCensoDesdeHistorias([a, b], chile, [1, 2, 21]);
    expect(filasDe(r).map((f) => f.cama)).toEqual([1, 21]);
  });

  it("edad 67 → rango 65–69 y ningún campo con 67", () => {
    const resp = { ok: true, historias: [], censo: [ocupada(7, { edad: 67 })] };
    const r = L.tensCensoDesdeHistorias(resp, chile);
    const f = fila(r, 0);
    expect(f.rangoEdad).toBe("65–69");
    for (const v of Object.values(f)) expect(v).not.toBe(67);
    expect(JSON.stringify(f)).not.toMatch(/\b67\b/);
  });
});

describe("hora de ingreso local de Chile → ISO", () => {
  it("diciembre (UTC−3): 2026-12-07 03:15 → 06:15Z", () => {
    expect(L.tensLocalAIso("2026-12-07 03:15", chile)).toBe("2026-12-07T06:15:00.000Z");
    const r = L.tensCensoDesdeHistorias({ ok: true, censo: [ocupada(1, { ingreso: "2026-12-07 03:15" })] }, chile);
    expect(fila(r, 0).ingreso).toBe("2026-12-07T06:15:00.000Z");
  });

  it("julio (UTC−4): 2026-07-15 03:15 → 07:15Z", () => {
    expect(L.tensLocalAIso("2026-07-15 03:15", chile)).toBe("2026-07-15T07:15:00.000Z");
  });

  it("desfase fijo, fecha sola = 00:00, y texto inválido → null", () => {
    expect(L.tensLocalAIso("2026-12-07 03:15", -180)).toBe("2026-12-07T06:15:00.000Z");
    expect(L.tensLocalAIso("2026-07-15", chile)).toBe("2026-07-15T04:00:00.000Z");
    expect(L.tensLocalAIso("2026-02-31 10:00", chile)).toBeNull();
    expect(L.tensLocalAIso("07/12/2026", chile)).toBeNull();
  });
});

describe("camino PLANILLA: hoja CAMAS_ESTADO del RCE", () => {
  it("vacías (OCUPADA falso o PATIENT_ID vacío) y camas de prueba no aparecen; solo campos permitidos", () => {
    const r = L.tensCensoDesdeHoja(hoja(), chile, 18);
    expect(r.ok).toBe(true);
    const filas = filasDe(r);
    expect(filas.map((f) => f.cama)).toEqual([1, 4]);
    expect(filas[0]).toEqual({ pid: PID(1), cama: 1, ingreso: "2026-12-07T06:15:00.000Z", sexo: "F", rangoEdad: "65–69" });
    // Sin TS_INGRESO: FECHA_INGRESO a las 00:00 de Chile (julio, UTC−4).
    expect(fila(r, 1).ingreso).toBe("2026-07-15T04:00:00.000Z");
    const json = JSON.stringify(r);
    for (const prohibido of ["Nombre Ficticio", "11.111.111-1", "Dx ficticio", "nombre", "rut", "diagnostico"]) {
      expect(json).not.toContain(prohibido);
    }
    expect(json).not.toMatch(/\b67\b/);
  });

  it("encabezado faltante → ok:false", () => {
    expect(L.tensCensoDesdeHoja(hoja(ENC.filter((c) => c !== "TS_INGRESO")), chile)).toEqual({ ok: false, error: "FORMATO_CENSO" });
    expect(L.tensCensoDesdeHoja([["CAMAS_ESTADO"], ["OTRA", "COSA"]], chile).ok).toBe(false);
  });

  it("una ocupada con ingreso ilegible → ok:false y cero filas", () => {
    const h = hoja();
    const cama1 = h[2] ?? [];
    cama1[ENC.indexOf("TS_INGRESO")] = "ayer";
    cama1[ENC.indexOf("FECHA_INGRESO")] = "";
    expect(L.tensCensoDesdeHoja(h, chile)).toEqual({ ok: false, error: "FORMATO_CENSO" });
  });

  it("FECHA_INGRESO como Date de Sheets se lee en la hora local", () => {
    const h = hoja();
    (h[5] ?? [])[ENC.indexOf("FECHA_INGRESO")] = new Date("2026-07-15T04:00:00.000Z"); // medianoche en Chile
    const r = L.tensCensoDesdeHoja(h, chile, 18);
    expect(fila(r, 1).ingreso).toBe("2026-07-15T04:00:00.000Z");
  });
});

describe("puente: copia guardada y servida con llave de solo lectura", () => {
  const LECTURA = "llave-lectura-de-prueba";
  const LLAVE_RCE = "llave-rce-ficticia-no-real";

  function puente() {
    const a = almacenMemoria({ LECTURA_LLAVE_HASH: utilNode.sha256(LECTURA), RCE_LLAVE: LLAVE_RCE });
    const lectura = L.tensCensoDesdeHistorias(historias(), chile);
    expect(L.tensPuenteGuardar(a, new Date("2026-12-07T12:00:00Z"), lectura).ok).toBe(true);
    return a;
  }

  it("llave correcta + accion censo → filas, censoEn y estado; nunca la llave del RCE", () => {
    const a = puente();
    const r = L.tensPuenteAtender({ llave: LECTURA, accion: "censo" }, a, utilNode);
    expect(r.ok).toBe(true);
    expect(filasDe(r)).toHaveLength(3);
    expect((r as unknown as { censoEn: string }).censoEn).toBe("2026-12-07T12:00:00.000Z");
    expect((r as unknown as { estado: string }).estado).toBe("OK");
    expect(JSON.stringify(r)).not.toContain(LLAVE_RCE);
  });

  it("llave errada → LLAVE; otra acción → ACCION; la llave del RCE no sirve", () => {
    const a = puente();
    expect(L.tensPuenteAtender({ llave: "otra", accion: "censo" }, a, utilNode)).toEqual({ ok: false, error: "LLAVE" });
    expect(L.tensPuenteAtender({ llave: LLAVE_RCE, accion: "censo" }, a, utilNode)).toEqual({ ok: false, error: "LLAVE" });
    expect(L.tensPuenteAtender(null, a, utilNode)).toEqual({ ok: false, error: "LLAVE" });
    for (const accion of ["sincronizar", "historias", "desdeKaptus", "egresoRce", ""]) {
      expect(L.tensPuenteAtender({ llave: LECTURA, accion }, a, utilNode)).toEqual({ ok: false, error: "ACCION" });
    }
  });

  it("un error del RCE conserva la copia anterior y deja solo el código", () => {
    const a = puente();
    const antes = a.props.CENSO_FILAS;
    const g = L.tensPuenteGuardar(a, new Date("2026-12-07T12:05:00Z"), { ok: false, error: "RCE_APAGADO", detalle: "texto del RCE" });
    expect(g).toEqual({ ok: false, error: "RCE_APAGADO" });
    expect(a.props.CENSO_FILAS).toBe(antes);
    expect(a.props.CENSO_EN).toBe("2026-12-07T12:00:00.000Z");
    expect(a.props.ESTADO).toBe("RCE_APAGADO");
    expect(JSON.stringify(a.props)).not.toContain("texto del RCE");
  });

  it("en LLAVE no consulta antes de 2 minutos; en PLANILLA siempre", () => {
    const ahora = new Date("2026-12-07T12:00:00Z");
    expect(L.tensPuenteToca("LLAVE", "2026-12-07T11:58:30Z", ahora)).toBe(false);
    expect(L.tensPuenteToca("LLAVE", "2026-12-07T11:58:00Z", ahora)).toBe(true);
    expect(L.tensPuenteToca("LLAVE", null, ahora)).toBe(true);
    expect(L.tensPuenteToca("PLANILLA", "2026-12-07T11:59:50Z", ahora)).toBe(true);
  });
});

describe("servicio de TENS con origenCenso = PUENTE", () => {
  const filaP = { pid: PID(1), cama: 1, ingreso: "2026-12-07T06:15:00.000Z", sexo: "F", rangoEdad: "65–69" };

  it("un campo extra (nombre) se descarta", () => {
    const r = L.tensCensoDesdePuente({ ok: true, filas: [{ ...filaP, nombre: "Nombre Ficticio", rut: "1-9" }], censoEn: "2026-12-07T12:00:00.000Z", estado: "OK" });
    expect(r.ok).toBe(true);
    expect(fila(r, 0)).toEqual(filaP);
    expect(JSON.stringify(r)).not.toContain("Nombre Ficticio");
  });

  it("llave errada o fila mal formada → ok:false; sin censoEn → ok:false", () => {
    expect(L.tensCensoDesdePuente({ ok: false, error: "LLAVE" })).toEqual({ ok: false, error: "PUENTE_LLAVE" });
    expect(L.tensCensoDesdePuente({ ok: true, filas: [{ ...filaP, cama: "1" }], censoEn: "2026-12-07T12:00:00.000Z" }).ok).toBe(false);
    expect(L.tensCensoDesdePuente({ ok: true, filas: [{ ...filaP, rangoEdad: "67" }], censoEn: "2026-12-07T12:00:00.000Z" }).ok).toBe(false);
    expect(L.tensCensoDesdePuente({ ok: true, filas: [], censoEn: null })).toEqual({ ok: false, error: "PUENTE_SIN_CENSO" });
  });

  it("se aplica con la hora del puente y no retrocede", () => {
    const a = almacenMemoria();
    const c1 = L.tensCensoDesdePuente({ ok: true, filas: [filaP], censoEn: "2026-12-07T12:00:00.000Z", estado: "OK" });
    expect(L.tensAplicarCensoPuente(a, c1).ok).toBe(true);
    expect(a.props.CENSO_EN).toBe("2026-12-07T12:00:00.000Z");
    expect(a.hojas.CENSO).toEqual([{ ...filaP, ocupando: true, vistoEn: "2026-12-07T12:00:00.000Z" }]);
    const viejo = L.tensCensoDesdePuente({ ok: true, filas: [], censoEn: "2026-12-07T11:00:00.000Z", estado: "OK" });
    expect(L.tensAplicarCensoPuente(a, viejo)).toEqual({ ok: true, sinCambios: true });
    expect(a.hojas.CENSO).toHaveLength(1);
    expect(a.hojas.CENSO?.[0]?.ocupando).toBe(true);
  });
});

describe("Censo.gs como texto: la llave del RCE no sale del cuerpo del POST", () => {
  const texto = readFileSync(new URL("../../../backend/tens-apps-script/Censo.gs", import.meta.url), "utf8");
  const codigo = texto.replace(/\/\*[\s\S]*?\*\//g, "").replace(/\/\/[^\n]*/g, ""); // sin comentarios

  it("la variable que recibe RCE_LLAVE solo se usa como token del cuerpo", () => {
    const asignaciones = [...codigo.matchAll(/var\s+(\w+)\s*=\s*props\.getProperty\("RCE_LLAVE"\)/g)];
    expect(asignaciones).toHaveLength(1);
    const v = asignaciones[0]?.[1] ?? "SIN_VARIABLE";
    const usos = [...codigo.matchAll(new RegExp(`\\b${v}\\b`, "g"))].map((m) => codigo.slice(Math.max(0, m.index! - 40), m.index! + v.length + 40));
    // asignación, el «si falta» y el token del cuerpo
    expect(usos).toHaveLength(3);
    expect(usos.some((u) => /token:\s*\w+,\s*accion:/.test(u))).toBe(true);
    expect(codigo).toMatch(new RegExp(`payload:\\s*JSON\\.stringify\\(\\{\\s*token:\\s*${v}\\b`));
    expect(codigo).not.toMatch(new RegExp(`\\+\\s*${v}\\b|\\b${v}\\s*\\+`)); // nunca concatenada (URL, texto)
    expect(codigo).toMatch(/muteHttpExceptions:\s*true/);
  });

  it("RCE_LLAVE nunca en Logger, console ni en la respuesta web", () => {
    const v = /var\s+(\w+)\s*=\s*props\.getProperty\("RCE_LLAVE"\)/.exec(codigo)?.[1] ?? "SIN_VARIABLE";
    for (const linea of codigo.split("\n").filter((l) => /Logger\.|console\./.test(l))) {
      expect(linea).not.toMatch(new RegExp(`RCE_LLAVE|\\b${v}\\b|RCE_URL`));
    }
    const doPost = /function doPost[\s\S]*?\n\}/.exec(codigo)![0];
    expect(doPost).not.toMatch(/RCE_|getProperty/);
    expect(doPost).toMatch(/tensPuenteAtender\(/);
  });

  it("la única accion enviada al RCE es «historias» y no hay escrituras", () => {
    const acciones = [...codigo.matchAll(/accion:\s*"([^"]*)"/g)].map((m) => m[1]);
    expect(acciones).toEqual(["historias"]);
    expect(codigo).not.toMatch(/\.(setValue|setValues|appendRow|insertSheet|deleteRow|deleteRows|clear|clearContent|insertRow)\s*\(/);
    expect(codigo).not.toMatch(/SpreadsheetApp\.(create|getActive)/);
  });
});
