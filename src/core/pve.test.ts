import { describe, expect, it } from "vitest";
import { CRITERIOS_PVE, accesoPve, botonExtubacion, avisoMenos24hVm, horasDeVm, textoVm, motivoSinPve, bloquesPostExtub, contrastarControlesPve, checklistDelTurno, criteriosAptos, estadoFlujoPve, puedeIniciarPve, registrosPve } from "./pve";
import { turnoDe } from "./turnos";
import type { EventoClinico, LecturasPve } from "./tipos";

const t = (h: number, m = 0, d = 4) => new Date(2026, 10, d, h, m);
const base = (ahora: Date, id: string) => ({
  id,
  episodioId: "ep-1",
  hora: `${String(ahora.getHours()).padStart(2, "0")}:${String(ahora.getMinutes()).padStart(2, "0")}`,
  registradoEn: ahora.toISOString(),
  rutAutor: "x",
  comentario: ""
});
const LECT: LecturasPve = { fc: 80, pas: 120, pad: 70, fr: 18, spo2: 96, gcs: 15, volMinuto: 7, trabajoResp: "", secreciones: "" };
const SI = Array(8).fill(true) as boolean[];
const ctl = (modalidad: "CPAP_PS" | "ACVC", en: Date = t(8)) => ({ modalidad, registradoEn: en.toISOString() });

const checklist = (ahora: Date, criterios: boolean[] = SI): EventoClinico => ({
  ...base(ahora, "chk" + ahora.getTime()), tipo: "EVALUACION_PVE", criterios, apto: criteriosAptos(criterios), datos: "", extubacionFueraProtocolo: false
});
const inicio = (ahora: Date): EventoClinico[] => [
  { ...base(ahora, "ini" + ahora.getTime()), tipo: "INICIO_PVE", duracionMin: 30 },
  { ...base(ahora, "ci" + ahora.getTime()), tipo: "CONTROL_PVE", fase: "INICIAL", lecturas: LECT }
];
const extub = (ahora: Date): EventoClinico => ({ ...base(ahora, "ex" + ahora.getTime()), tipo: "EXTUBACION_PROGRAMADA", dispositivo: "CNAF" });

describe("checklist de PVE (8 criterios)", () => {
  it("son los 8 criterios de la hoja, con los textos del papel", () => {
    expect(CRITERIOS_PVE).toHaveLength(8);
    expect(CRITERIOS_PVE[0]).toBe("Resolución del cuadro");
    expect(CRITERIOS_PVE[7]).toBe("Hb ≥ 7");
  });

  it("apto solo si los 8 cumplen", () => {
    expect(criteriosAptos(SI)).toBe(true);
    expect(criteriosAptos([...SI.slice(0, 7), false])).toBe(false);
    expect(criteriosAptos(SI.slice(0, 7))).toBe(false);
  });

  it("sin checklist no se puede iniciar; con checklist no apto tampoco", () => {
    expect(puedeIniciarPve([], t(10))).toBe(false);
    expect(puedeIniciarPve([checklist(t(9), [true, true, false, true, true, true, true, true])], t(10))).toBe(false);
    expect(estadoFlujoPve([checklist(t(9), [false, ...SI.slice(1)])], t(10)).fase).toBe("NO_APTO");
  });

  it("con checklist apto se puede iniciar", () => {
    expect(puedeIniciarPve([checklist(t(9))], t(10))).toBe(true);
    expect(estadoFlujoPve([checklist(t(9))], t(10)).fase).toBe("APTO");
  });

  it("el checklist vale solo para su turno: el siguiente evalúa de nuevo", () => {
    const evs = [checklist(t(9))];
    expect(checklistDelTurno(evs, turnoDe(t(15)).clave)).not.toBeNull();
    expect(puedeIniciarPve(evs, t(21))).toBe(false);
    expect(estadoFlujoPve(evs, t(21)).fase).toBe("SIN_CHECKLIST");
  });

  it("si hay varios en el turno, vale el último", () => {
    const evs = [checklist(t(9), [false, ...SI.slice(1)]), checklist(t(11))];
    expect(estadoFlujoPve(evs, t(12)).fase).toBe("APTO");
  });
});

describe("PVE en curso: control inicial, cronómetro y 30 min", () => {
  it("el cronómetro parte con el control inicial", () => {
    const evs = [checklist(t(9)), ...inicio(t(10))];
    const e = estadoFlujoPve(evs, t(10, 12));
    expect(e.fase).toBe("EN_CURSO");
    expect(e.controlInicial).toBe(true);
    expect(e.control30).toBe(false);
    expect(e.pve.minutosTranscurridos).toBe(12);
    expect(e.pve.completa).toBe(false);
  });

  it("registra el control de los 30 min y la PVE queda cumplida", () => {
    const evs = [checklist(t(9)), ...inicio(t(10)), { ...base(t(10, 31), "c30"), tipo: "CONTROL_PVE", fase: "30MIN", lecturas: LECT } as EventoClinico];
    const e = estadoFlujoPve(evs, t(10, 32));
    expect(e.control30).toBe(true);
    expect(e.pve.completa).toBe(true);
  });

  it("no se puede iniciar otra PVE mientras hay una en curso", () => {
    expect(puedeIniciarPve([checklist(t(9)), ...inicio(t(10))], t(10, 5))).toBe(false);
  });

  it("al terminar tolerada queda 'terminada' (por extubar)", () => {
    const evs = [checklist(t(9)), ...inicio(t(10)), { ...base(t(10, 35), "fin"), tipo: "FIN_PVE", exitosa: true } as EventoClinico];
    expect(estadoFlujoPve(evs, t(10, 40)).fase).toBe("TERMINADA");
  });
});

describe("post extubación: 0, 30, 60 y 120 min, con plazos", () => {
  const evs = [checklist(t(9)), ...inicio(t(10)), { ...base(t(10, 35), "fin"), tipo: "FIN_PVE", exitosa: true } as EventoClinico, extub(t(11))];

  it("tras extubar la fase es post extubación con las cuatro horas calculadas (sin control de 48 h)", () => {
    const e = estadoFlujoPve(evs, t(11, 10));
    expect(e.fase).toBe("POST_EXTUBACION");
    const m = e.bloque!.momentos;
    expect(m.map((x) => x.id)).toEqual(["EXTUB", "30MIN", "60MIN", "120MIN"]);
    expect(m.map((x) => x.minutosFaltantes)).toEqual([-10, 20, 50, 110]);
    expect(m.every((x) => !x.registrado)).toBe(true);
    expect(m.map((x) => x.estado)).toEqual(["TOCA", "PROXIMO", "PROXIMO", "PROXIMO"]);
  });

  it("cada control tiene su plazo: pasado, queda desierto y deja de pedirse (Diego, 22-nov-2026)", () => {
    // 30 min toca desde las 11:25 hasta las 12:00; el de 120 min, hasta las 17:00 (6 h).
    expect(estadoFlujoPve(evs, t(11, 26)).bloque!.momentos.find((x) => x.id === "30MIN")!.estado).toBe("TOCA");
    const a12 = estadoFlujoPve(evs, t(12, 1)).bloque!.momentos;
    expect(a12.find((x) => x.id === "EXTUB")!.estado).toBe("DESIERTO");
    expect(a12.find((x) => x.id === "30MIN")!.estado).toBe("DESIERTO");
    expect(a12.find((x) => x.id === "60MIN")!.estado).toBe("TOCA");
    expect(estadoFlujoPve(evs, t(16, 59)).bloque!.momentos.find((x) => x.id === "120MIN")!.estado).toBe("TOCA");
    expect(estadoFlujoPve(evs, t(17, 0)).bloque!.momentos.every((x) => x.estado === "DESIERTO")).toBe(true);
    // Sin nada que anotar, la tarjeta ya no ofrece «Post extubación: registrar».
    expect(accesoPve("NATURAL", null, evs, t(17, 0))?.texto ?? "").not.toMatch(/Post extubación/);
  });

  it("la vigilancia se cierra al terminar el turno en que se cumplen las 48 h", () => {
    // Extubado el 4 a las 11:00: las 48 h son el 6 a las 11:00, turno día que termina a las 20:00.
    expect(estadoFlujoPve(evs, t(19, 59, 6)).fase).toBe("POST_EXTUBACION");
    const e = estadoFlujoPve(evs, t(20, 0, 6));
    expect(e.bloque).toBeNull();
    expect(e.fase).toBe("CERRADA");
  });

  it("marca lo ya registrado", () => {
    const re = { ...base(t(11, 31), "r30"), tipo: "REEVAL_POST_EXTUB", momento: "30MIN", fc: 85, pam: 80, gcs: 15, fr: 20, fio2: 35, spo2: 95, trabajoResp: "", manejoSecreciones: "" } as EventoClinico;
    const m = bloquesPostExtub([...evs, re], t(11, 40))[0]!.momentos;
    expect(m.find((x) => x.id === "30MIN")!.registrado).toBe(true);
    expect(m.find((x) => x.id === "60MIN")!.registrado).toBe(false);
  });

  it("la falla post extubación queda en el bloque", () => {
    const falla = { ...base(t(13), "f"), tipo: "FALLA_POST_EXTUB", falla: true, hipotesis: "Fatiga muscular", observaciones: "" } as EventoClinico;
    expect(bloquesPostExtub([...evs, falla], t(13, 5))[0]!.falla?.hipotesis).toBe("Fatiga muscular");
  });

  it("una reintubación cierra el bloque", () => {
    const re = { ...base(t(12), "rt"), tipo: "REINTUBACION", via: "TET", calibre: "8.0", fijacionCm: "22" } as EventoClinico;
    const b = bloquesPostExtub([...evs, re], t(12, 5));
    expect(b[0]!.reintubado).toBe(true);
    expect(estadoFlujoPve([...evs, re], t(12, 5)).bloque).toBeNull();
  });

  it("dos extubaciones forman dos bloques independientes", () => {
    const re = { ...base(t(12), "rt"), tipo: "REINTUBACION", via: "TET", calibre: "8.0", fijacionCm: "22" } as EventoClinico;
    expect(bloquesPostExtub([...evs, re, extub(t(18))], t(18, 5))).toHaveLength(2);
  });
});

describe("hoja de registro de PVE", () => {
  it("agrupa cada PVE con su control inicial, 30 min y fin", () => {
    const evs = [
      checklist(t(9)), ...inicio(t(10)),
      { ...base(t(10, 31), "c30"), tipo: "CONTROL_PVE", fase: "30MIN", lecturas: LECT } as EventoClinico,
      { ...base(t(10, 35), "fin"), tipo: "FIN_PVE", exitosa: false } as EventoClinico,
      ...inicio(t(15, 0, 5))
    ];
    const r = registrosPve(evs);
    expect(r).toHaveLength(2);
    expect(r[0]!.inicio?.lecturas.fc).toBe(80);
    expect(r[0]!.treintaMin).not.toBeNull();
    expect(r[0]!.fin?.exitosa).toBe(false);
    expect(r[1]!.treintaMin).toBeNull();
    expect(r[1]!.numero).toBe(2);
  });
});

describe("entrada directa a la PVE desde la tarjeta de la cama", () => {
  it("un ventilado en CPAP/PS sin checklist: 'Evaluar PVE diaria'", () => {
    expect(accesoPve("TET", ctl("CPAP_PS"), [], t(9))).toEqual({ texto: "Evaluar PVE diaria", destacado: false });
  });

  it("solo con TET y el último control en CPAP+PS: en otra modalidad, con TQT o natural no se ofrece, y dice por qué", () => {
    expect(accesoPve("TET", ctl("ACVC"), [], t(9))).toBeNull();
    expect(accesoPve("TQT", ctl("CPAP_PS"), [], t(9))).toBeNull();
    expect(accesoPve("NATURAL", ctl("CPAP_PS"), [], t(9))).toBeNull();
    expect(motivoSinPve("TET", ctl("ACVC"), [])).toMatch(/CPAP\+PS/);
    expect(motivoSinPve("TQT", ctl("CPAP_PS"), [])).toMatch(/TQT/);
    expect(motivoSinPve("NATURAL", null, [])).toMatch(/solo con TET/);
  });

  it("un control en CPAP+PS anterior a una reintubación no habilita la PVE", () => {
    const reint: EventoClinico = { ...base(t(10), "re"), tipo: "REINTUBACION", via: "TET", calibre: "7.5", fijacionCm: "22" };
    expect(accesoPve("TET", ctl("CPAP_PS", t(9)), [reint], t(11))).toBeNull();
    expect(motivoSinPve("TET", ctl("CPAP_PS", t(9)), [reint])).toMatch(/posterior a la intubación/);
    expect(accesoPve("TET", ctl("CPAP_PS", t(10, 30)), [reint], t(11))).toEqual({ texto: "Evaluar PVE diaria", destacado: false });
  });

  it("apto: 'Iniciar PVE'; no apto: lo dice; en curso: 'Continuar PVE'", () => {
    expect(accesoPve("TET", ctl("CPAP_PS"), [checklist(t(9))], t(9, 10))).toEqual({ texto: "Iniciar PVE", destacado: true });
    const no = SI.map((x, i) => (i === 0 ? false : x));
    expect(accesoPve("TET", ctl("CPAP_PS"), [checklist(t(9), no)], t(9, 10))?.texto).toMatch(/no apto/);
    expect(accesoPve("TET", ctl("ACVC"), [checklist(t(9)), ...inicio(t(10))], t(10, 5))).toEqual({ texto: "Continuar PVE", destacado: true });
  });

  it("extubado: avisa cuando toca un control post extubación, aunque ya tenga vía aérea natural", () => {
    const fin: EventoClinico = { ...base(t(10, 40), "fin"), tipo: "FIN_PVE", exitosa: true };
    const evs = [checklist(t(9)), ...inicio(t(10)), fin, extub(t(11))];
    expect(accesoPve("NATURAL", null, evs, t(11, 31))).toEqual({ texto: "Post extubación: hacer control", destacado: true });
  });
});

describe("contraste del control de inicio con el de término", () => {
  it("pone lado a lado cada dato de la hoja con su diferencia", () => {
    const fin: LecturasPve = { ...LECT, fc: 96, fr: 26, pas: 135, spo2: 93, volMinuto: 7, trabajoResp: "Aumentado", secreciones: "Escasas" };
    const f = contrastarControlesPve({ ...LECT, trabajoResp: "Sin aumento", secreciones: "Escasas" }, fin);
    expect(f.map((x) => x.etiqueta)).toEqual(["Frec. cardiaca", "Frec. respiratoria", "Presión arterial", "SpO₂", "Glasgow", "Volumen minuto", "Trabajo respiratorio", "Secreciones bronquiales"]);
    expect(f[0]).toMatchObject({ inicio: "80", termino: "96", diferencia: "+16" });
    expect(f[2]).toMatchObject({ inicio: "120/70", termino: "135/70", diferencia: "+15" });
    expect(f[3]).toMatchObject({ diferencia: "-3" });
    expect(f[5]).toMatchObject({ diferencia: "=" });
    expect(f[6]).toMatchObject({ inicio: "Sin aumento", termino: "Aumentado", diferencia: null });
  });

  it("sin control de término, el inicio queda solo", () => {
    const f = contrastarControlesPve(LECT, null);
    expect(f[0]).toMatchObject({ inicio: "80", termino: "—", diferencia: null });
  });
});

describe("eventos guardados en el mismo instante", () => {
  it("el control inicial se reconoce aunque llegue antes que el inicio con la misma hora", () => {
    const [ini, ctl] = inicio(t(10));
    const r = registrosPve([checklist(t(9)), ctl!, ini!]).at(-1);
    expect(r?.inicio?.fase).toBe("INICIAL");
  });
});

describe("PVE superada sin extubar y PVE no tolerada", () => {
  const fin = (ahora: Date, exitosa: boolean): EventoClinico => ({ ...base(ahora, "fin" + ahora.getTime()), tipo: "FIN_PVE", exitosa });
  it("tolerada: queda por registrar la extubación", () => {
    expect(estadoFlujoPve([checklist(t(9)), ...inicio(t(10)), fin(t(10, 35), true)], t(10, 40)).fase).toBe("TERMINADA");
  });
  it("tolerada sin extubar: la PVE del turno se cierra y no se ofrece otra", () => {
    const sin: EventoClinico = { ...base(t(10, 45), "sin"), tipo: "PVE_SIN_EXTUBAR", motivo: "espera de evaluación de deglución" };
    const evs = [checklist(t(9)), ...inicio(t(10)), fin(t(10, 35), true), sin];
    expect(estadoFlujoPve(evs, t(11)).fase).toBe("CERRADA");
    expect(accesoPve("TET", ctl("CPAP_PS", t(10, 50)), evs, t(11))).toBeNull();
  });
  it("tolerada, extubada y reintubada: esa PVE ya se usó y no vuelve a «por extubar» (7-dic-2026)", () => {
    const ext: EventoClinico = { ...base(t(10, 45), "ext"), tipo: "EXTUBACION_PROGRAMADA", dispositivo: "CNAF" } as EventoClinico;
    const re: EventoClinico = { ...base(t(11, 30), "re"), tipo: "REINTUBACION", via: "TET", calibre: "7.5", fijacionCm: "21" } as EventoClinico;
    expect(estadoFlujoPve([checklist(t(9)), ...inicio(t(10)), fin(t(10, 35), true), ext, re], t(12)).fase).toBe("CERRADA");
  });
  it("no tolerada: cerrada, sin ofrecer la extubación", () => {
    const evs = [checklist(t(9)), ...inicio(t(10)), fin(t(10, 20), false)];
    expect(estadoFlujoPve(evs, t(10, 30)).fase).toBe("CERRADA");
    expect(accesoPve("TET", ctl("CPAP_PS"), evs, t(10, 30))).toBeNull();
  });
});

describe("aviso de menos de 24 h de VM (no bloquea)", () => {
  const reint = (ahora: Date): EventoClinico => ({ ...base(ahora, "re" + ahora.getTime()), tipo: "REINTUBACION", via: "TET", calibre: "7.5", fijacionCm: "22" });
  const tet = (extra: { diasVM?: number; ingresadoEn?: string } = {}) => ({ viaAereaActual: "TET" as const, diasVM: 0, ...extra });
  it("cuenta desde la última intubación registrada", () => {
    const h = horasDeVm(tet(), [reint(t(2))], null, t(10));
    expect(h?.horas).toBe(8);
    expect(avisoMenos24hVm(h)).toMatch(/^Menos de 24 h de VM: 8 h \(desde las 02:00\)/);
  });
  it("un episodio antiguo que ya trae días de VM no avisa", () => {
    expect(avisoMenos24hVm(horasDeVm(tet({ diasVM: 3 }), [], null, t(10)))).toBeNull();
  });
  it("llegó intubado: la hora cero es la del ingreso (la urgencia no cuenta)", () => {
    expect(horasDeVm(tet({ ingresadoEn: t(9).toISOString() }), [], null, t(10))?.horas).toBe(1);
    // Corregir la hora de ingreso corrige la VM.
    expect(horasDeVm(tet({ ingresadoEn: t(2).toISOString() }), [], null, t(10))?.horas).toBe(8);
    // Una reintubación posterior manda sobre el ingreso.
    expect(horasDeVm(tet({ ingresadoEn: t(2).toISOString() }), [reint(t(9))], null, t(10))?.horas).toBe(1);
  });
  it("sin hora de ingreso (registro antiguo): desde el primer control; sin nada, no se sabe", () => {
    expect(horasDeVm(tet(), [], t(9).toISOString(), t(10))?.horas).toBe(1);
    expect(avisoMenos24hVm(horasDeVm(tet(), [reint(t(9, 0, 3))], null, t(10)))).toBeNull();
    expect(horasDeVm(tet(), [], null, t(10))).toBeNull();
  });
  it("con vía natural no hay VM que contar", () => {
    expect(horasDeVm({ viaAereaActual: "NATURAL", diasVM: 0, ingresadoEn: t(2).toISOString() }, [], null, t(10))).toBeNull();
  });
  it("«VM 8 h» el primer día; después días completos de 24 h", () => {
    expect(textoVm({ horas: 8, desde: null })).toBe("VM 8 h");
    expect(textoVm({ horas: 24, desde: null })).toBe("VM 1 d");
    expect(textoVm({ horas: 77, desde: null })).toBe("VM 3 d");
    expect(textoVm(null)).toBeNull();
  });
});

describe("un solo botón de extubación: fuera de protocolo antes de 24 h de VM, PVE después", () => {
  const ingreso = (horas: number) => ({ viaAereaActual: "TET" as const, diasVM: 0, ingresadoEn: new Date(t(10).getTime() - horas * 3_600_000).toISOString() });
  it("con menos de 24 h, con cualquier modo, es extubación fuera de protocolo", () => {
    expect(botonExtubacion(ingreso(5), ctl("ACVC"), [], null, t(10))).toEqual({ tipo: "FUERA_PROTOCOLO" });
    expect(botonExtubacion(ingreso(23), ctl("CPAP_PS"), [], null, t(10))).toEqual({ tipo: "FUERA_PROTOCOLO" });
  });
  it("desde las 24 h es la PVE (con su regla: último control en CPAP+PS)", () => {
    expect(botonExtubacion(ingreso(30), ctl("CPAP_PS"), [], null, t(10))?.tipo).toBe("PVE");
    expect(botonExtubacion(ingreso(30), ctl("ACVC"), [], null, t(10))).toBeNull();
  });
  it("sin vía aérea artificial no hay botón de extubación", () => {
    expect(botonExtubacion({ viaAereaActual: "NATURAL", diasVM: 0, ingresadoEn: t(5).toISOString() }, null, [], null, t(10))).toBeNull();
  });
});

describe("control inmediato post extubacion", () => {
  it("toca al extubar y deja de tocar al registrarlo", () => {
    const t = new Date("2026-11-13T14:00:00");
    const ex: EventoClinico = { ...base(t, "ex1"), tipo: "EXTUBACION_PROGRAMADA", dispositivo: "CNAF", sinPve: "MENOS_24H_VM" } as EventoClinico;
    const ahora = new Date(t.getTime() + 2 * 60_000);
    expect(accesoPve("NATURAL" as never, null, [ex], ahora)?.texto).toBe("Post extubación: hacer control");
    const re = { ...base(new Date(t.getTime() + 60_000), "re1"), tipo: "REEVAL_POST_EXTUB", momento: "EXTUB", fc: 90, pam: null, gcs: null, fr: 20, fio2: null, spo2: 95, trabajoResp: "", manejoSecreciones: "" } as unknown as EventoClinico;
    expect(accesoPve("NATURAL" as never, null, [ex, re], ahora)).toBeNull();
  });
});
