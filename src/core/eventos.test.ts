import { describe, expect, it } from "vitest";
import {
  bnmVigente,
  contarIntubaciones,
  estadoProno,
  estadoPve,
  eventosDeRiesgo,
  viaAereaVigente,
  aplicarEventoAEpisodio
} from "./eventos";
import { unEpisodio, unEvento } from "./fixtures";
import { pideControl } from "./eventos";
import { describirEvento } from "./nota-alma";
import { narrarEventos } from "./texto-evolucion";
import type { EventoClinico } from "./tipos";

const EN = (iso: string) => ({ registradoEn: iso });

describe("viaAereaVigente", () => {
  it("mantiene la via de ingreso si no hay eventos", () => {
    expect(viaAereaVigente("TET", [])).toBe("TET");
  });

  it("una extubacion programada deja la via natural", () => {
    const ev = unEvento<Extract<EventoClinico, { tipo: "EXTUBACION_PROGRAMADA" }>>({
      tipo: "EXTUBACION_PROGRAMADA",
      dispositivo: "CNAF"
    });
    expect(viaAereaVigente("TET", [ev])).toBe("NATURAL");
  });

  it("una autoextubacion tambien deja la via natural", () => {
    const ev = unEvento<Extract<EventoClinico, { tipo: "AUTOEXTUBACION" }>>({
      tipo: "AUTOEXTUBACION",
      dispositivo: "VMNI"
    });
    expect(viaAereaVigente("TET", [ev])).toBe("NATURAL");
  });

  it("aplica los eventos en orden cronologico: extubacion y luego reintubacion", () => {
    const extub = unEvento<Extract<EventoClinico, { tipo: "AUTOEXTUBACION" }>>({
      tipo: "AUTOEXTUBACION",
      dispositivo: "CNAF",
      ...EN("2026-11-04T14:00:00.000Z")
    });
    const reint = unEvento<Extract<EventoClinico, { tipo: "REINTUBACION" }>>({
      tipo: "REINTUBACION",
      via: "TET",
      calibre: "8.0",
      fijacionCm: "22",
      ...EN("2026-11-04T14:40:00.000Z")
    });
    // Se pasan desordenados a proposito: el reductor debe ordenarlos.
    expect(viaAereaVigente("TET", [reint, extub])).toBe("TET");
  });

  it("una traqueostomia muta la via a TQT", () => {
    const ev = unEvento<Extract<EventoClinico, { tipo: "TRAQUEOSTOMIA" }>>({
      tipo: "TRAQUEOSTOMIA",
      calibre: "8.0"
    });
    expect(viaAereaVigente("TET", [ev])).toBe("TQT");
  });

  it("un ajuste de tubo NO altera la via aerea", () => {
    const ev = unEvento<Extract<EventoClinico, { tipo: "AJUSTE_TUBO" }>>({
      tipo: "AJUSTE_TUBO",
      fijacionCm: "23",
      motivo: "DESPLAZAMIENTO_SUPERFICIAL"
    });
    expect(viaAereaVigente("TET", [ev])).toBe("TET");
  });
});

describe("contarIntubaciones", () => {
  it("un ajuste de tubo no contamina la estadistica de intubaciones (regla 3.B)", () => {
    const ajuste = unEvento<Extract<EventoClinico, { tipo: "AJUSTE_TUBO" }>>({
      tipo: "AJUSTE_TUBO",
      fijacionCm: "23",
      motivo: "CONTROL_RADIOLOGICO"
    });
    const reint = unEvento<Extract<EventoClinico, { tipo: "REINTUBACION" }>>({
      tipo: "REINTUBACION",
      via: "TET",
      calibre: "7.5",
      fijacionCm: "21"
    });
    expect(contarIntubaciones([ajuste, ajuste, reint])).toBe(1);
  });
});

describe("estadoPve (cronometro de 30 min)", () => {
  const inicio = unEvento<Extract<EventoClinico, { tipo: "INICIO_PVE" }>>({
    tipo: "INICIO_PVE",
    duracionMin: 30,
    ...EN("2026-11-04T13:00:00.000Z")
  });

  it("no hay PVE activa sin eventos", () => {
    expect(estadoPve([], new Date("2026-11-04T13:00:00.000Z")).activa).toBe(false);
  });

  it("cuenta los minutos transcurridos y restantes", () => {
    const e = estadoPve([inicio], new Date("2026-11-04T13:18:00.000Z"));
    expect(e.activa).toBe(true);
    expect(e.minutosTranscurridos).toBe(18);
    expect(e.minutosRestantes).toBe(12);
    expect(e.completa).toBe(false);
  });

  it("marca completa al cumplir el tiempo de protocolo", () => {
    const e = estadoPve([inicio], new Date("2026-11-04T13:30:00.000Z"));
    expect(e.completa).toBe(true);
    expect(e.minutosRestantes).toBe(0);
  });

  it("no deja minutos restantes negativos si se pasa del tiempo", () => {
    const e = estadoPve([inicio], new Date("2026-11-04T14:30:00.000Z"));
    expect(e.minutosRestantes).toBe(0);
    expect(e.minutosTranscurridos).toBe(90);
  });

  it("un FIN_PVE posterior cierra la prueba", () => {
    const fin = unEvento<Extract<EventoClinico, { tipo: "FIN_PVE" }>>({
      tipo: "FIN_PVE",
      exitosa: true,
      ...EN("2026-11-04T13:31:00.000Z")
    });
    expect(estadoPve([inicio, fin], new Date("2026-11-04T13:40:00.000Z")).activa).toBe(false);
  });
});

describe("estadoProno (horas acumuladas por ciclos)", () => {
  const iniciar = (iso: string) =>
    unEvento<Extract<EventoClinico, { tipo: "INICIO_PRONO" }>>({ tipo: "INICIO_PRONO", ...EN(iso) });
  const supinar = (iso: string) =>
    unEvento<Extract<EventoClinico, { tipo: "SUPINACION" }>>({ tipo: "SUPINACION", ...EN(iso) });

  const ahora = new Date("2026-11-05T12:00:00.000Z");

  it("sin eventos no hay prono", () => {
    const p = estadoProno([], ahora);
    expect(p.enProno).toBe(false);
    expect(p.horasAcumuladas).toBe(0);
    expect(p.ciclosCompletados).toBe(0);
  });

  it("acumula un ciclo cerrado", () => {
    const p = estadoProno(
      [iniciar("2026-11-04T10:00:00.000Z"), supinar("2026-11-05T02:00:00.000Z")],
      ahora
    );
    expect(p.ciclosCompletados).toBe(1);
    expect(p.horasAcumuladas).toBe(16);
    expect(p.enProno).toBe(false);
  });

  it("suma varios ciclos", () => {
    const p = estadoProno(
      [
        iniciar("2026-11-03T10:00:00.000Z"),
        supinar("2026-11-03T22:00:00.000Z"),
        iniciar("2026-11-04T10:00:00.000Z"),
        supinar("2026-11-04T18:00:00.000Z")
      ],
      ahora
    );
    expect(p.ciclosCompletados).toBe(2);
    expect(p.horasAcumuladas).toBe(20);
  });

  it("cuenta el ciclo en curso hasta ahora", () => {
    const p = estadoProno([iniciar("2026-11-05T06:00:00.000Z")], ahora);
    expect(p.enProno).toBe(true);
    expect(p.ciclosCompletados).toBe(0);
    expect(p.horasAcumuladas).toBe(6);
  });

  it("un segundo INICIO_PRONO sin supinacion intermedia no reinicia el reloj", () => {
    const p = estadoProno(
      [iniciar("2026-11-05T06:00:00.000Z"), iniciar("2026-11-05T09:00:00.000Z")],
      ahora
    );
    expect(p.horasAcumuladas).toBe(6);
  });
});

describe("bnmVigente", () => {
  it("queda vigente tras un inicio", () => {
    const ini = unEvento<Extract<EventoClinico, { tipo: "INICIO_BNM" }>>({
      tipo: "INICIO_BNM",
      farmaco: "Rocuronio",
      ...EN("2026-11-04T10:00:00.000Z")
    });
    expect(bnmVigente([ini])).toBe(true);
  });

  it("se apaga con el fin posterior", () => {
    const ini = unEvento<Extract<EventoClinico, { tipo: "INICIO_BNM" }>>({
      tipo: "INICIO_BNM",
      farmaco: "Atracurio",
      ...EN("2026-11-04T10:00:00.000Z")
    });
    const fin = unEvento<Extract<EventoClinico, { tipo: "FIN_BNM" }>>({
      tipo: "FIN_BNM",
      ...EN("2026-11-04T16:00:00.000Z")
    });
    expect(bnmVigente([ini, fin])).toBe(false);
  });
});

describe("eventosDeRiesgo", () => {
  it("selecciona solo los eventos que disparan gestion de riesgo", () => {
    const autoext = unEvento<Extract<EventoClinico, { tipo: "AUTOEXTUBACION" }>>({
      tipo: "AUTOEXTUBACION",
      dispositivo: "CNAF"
    });
    const cultivo = unEvento<Extract<EventoClinico, { tipo: "TOMA_CULTIVO" }>>({
      tipo: "TOMA_CULTIVO",
      muestra: "aspirado traqueal"
    });
    const riesgos = eventosDeRiesgo([autoext, cultivo]);
    expect(riesgos).toHaveLength(1);
    expect(riesgos[0]?.tipo).toBe("AUTOEXTUBACION");
  });
});

describe("aplicarEventoAEpisodio", () => {
  const ep = unEpisodio({ viaAereaActual: "TET", calibreVia: "8.0", fijacionCm: "22" });

  it("la autoextubación deja la vía natural y borra calibre y fijación", () => {
    const n = aplicarEventoAEpisodio(ep, unEvento<Extract<EventoClinico, { tipo: "AUTOEXTUBACION" }>>({ tipo: "AUTOEXTUBACION", dispositivo: "CNAF" }));
    expect(n).toMatchObject({ viaAereaActual: "NATURAL", calibreVia: null, fijacionCm: null });
  });

  it("la reintubación fija vía, calibre y fijación", () => {
    const natural = { ...ep, viaAereaActual: "NATURAL" as const, calibreVia: null, fijacionCm: null };
    const n = aplicarEventoAEpisodio(natural, unEvento<Extract<EventoClinico, { tipo: "REINTUBACION" }>>({ tipo: "REINTUBACION", via: "TET", calibre: "7.5", fijacionCm: "21" }));
    expect(n).toMatchObject({ viaAereaActual: "TET", calibreVia: "7.5", fijacionCm: "21" });
  });

  it("la traqueostomía deja TQT con collarín", () => {
    const n = aplicarEventoAEpisodio(ep, unEvento<Extract<EventoClinico, { tipo: "TRAQUEOSTOMIA" }>>({ tipo: "TRAQUEOSTOMIA", calibre: "8.0" }));
    expect(n).toMatchObject({ viaAereaActual: "TQT", fijacionCm: "Collarín" });
  });

  it("un ajuste de tubo cambia solo los centímetros, no la vía", () => {
    const n = aplicarEventoAEpisodio(ep, unEvento<Extract<EventoClinico, { tipo: "AJUSTE_TUBO" }>>({ tipo: "AJUSTE_TUBO", fijacionCm: "23", motivo: "CONTROL_RADIOLOGICO" }));
    expect(n).toMatchObject({ viaAereaActual: "TET", fijacionCm: "23" });
  });

  it("un evento que no toca la vía devuelve el mismo objeto (sin versión nueva)", () => {
    expect(aplicarEventoAEpisodio(ep, unEvento<Extract<EventoClinico, { tipo: "CAMBIO_HMEF" }>>({ tipo: "CAMBIO_HMEF" }))).toBe(ep);
  });
});

describe("eventos que se monitorizan con un control", async () => {
  const { eventosSinMonitorizar } = await import("./eventos");
  const { unControl, unEvento } = await import("./fixtures");
  const puncion = unEvento({ tipo: "ASISTENCIA_PROCEDIMIENTO", procedimiento: "Punción lumbar", registradoEn: "2026-11-13T10:40:00.000Z" } as never);
  const filtro = unEvento({ tipo: "CAMBIO_FILTRO", elemento: "HEPA", registradoEn: "2026-11-13T10:41:00.000Z" } as never);
  const previo = unControl({ id: "c0", registradoEn: "2026-11-13T08:00:00.000Z" });
  it("un procedimiento sin control despues queda sin monitorizacion; un cambio de filtro no la pide", () => {
    expect(eventosSinMonitorizar([puncion, filtro], [previo]).map((e) => e.id)).toEqual([puncion.id]);
  });
  it("ajustar el tubo y cambiar HME, TrachCare o HEPA no piden monitorizacion (Diego, 26-nov-2026)", () => {
    const otros = [
      unEvento({ tipo: "AJUSTE_TUBO", fijacionCm: "23", motivo: "CONTROL_RADIOLOGICO", registradoEn: "2026-11-13T10:42:00.000Z" } as never),
      unEvento({ tipo: "CAMBIO_HMEF", registradoEn: "2026-11-13T10:43:00.000Z" } as never),
      unEvento({ tipo: "CAMBIO_FILTRO", elemento: "TRACHCARE", registradoEn: "2026-11-13T10:44:00.000Z" } as never)
    ];
    expect(eventosSinMonitorizar([...otros, filtro], [previo])).toEqual([]);
  });
  it("con su control ligado (o uno posterior) ya no", () => {
    expect(eventosSinMonitorizar([puncion], [previo, unControl({ id: "c1", registradoEn: "2026-11-13T10:45:00.000Z", eventoId: puncion.id })])).toEqual([]);
  });
  it("la extubacion por PVE se sigue con los controles de la PVE, no pide control", () => {
    expect(eventosSinMonitorizar([unEvento({ tipo: "EXTUBACION_PROGRAMADA", dispositivo: "CNAF", registradoEn: "2026-11-13T11:00:00.000Z" } as never)], [previo])).toEqual([]);
  });
  it("un evento registrado sin control a proposito no queda pendiente", () => {
    expect(eventosSinMonitorizar([{ ...puncion, sinControl: true } as never], [previo])).toEqual([]);
  });
  it("la extubacion fuera de protocolo tampoco: se sigue con los controles post extubacion", () => {
    expect(eventosSinMonitorizar([unEvento({ tipo: "EXTUBACION_PROGRAMADA", dispositivo: "CNAF", sinPve: "MENOS_24H_VM", registradoEn: "2026-11-13T11:00:00.000Z" } as never)], [previo])).toEqual([]);
  });
});

describe("evento libre (Diego, 22-nov-2026)", () => {
  const libre = (extra: object = {}) => unEvento<EventoClinico>({ tipo: "EVENTO_LIBRE", descripcion: "Desplazamiento de cánula", hora: "08:15", realizadaEn: new Date(2026, 10, 22, 8, 15).toISOString(), ...extra } as never);
  it("pide control salvo que se registre solo con la hora", () => {
    expect(pideControl(libre())).toBe(true);
    expect(pideControl(libre({ sinControl: true }))).toBe(false);
  });
  it("la línea de tiempo y la evolución lo nombran con su hora real", () => {
    expect(describirEvento(libre())).toBe("Desplazamiento de cánula");
    expect(narrarEventos([libre()], [libre()], [], 60).join(" ")).toMatch(/Desplazamiento de cánula a las 08:15 hrs/);
  });
});

describe("motivo de la reintubación (24-nov-2026, la lista del RCE)", () => {
  it("se narra en la evolución y en la nota", () => {
    const ext = unEvento<Extract<EventoClinico, { tipo: "EXTUBACION_PROGRAMADA" }>>({ tipo: "EXTUBACION_PROGRAMADA", dispositivo: "CNAF", hora: "10:00", registradoEn: "2026-11-24T13:00:00.000Z" });
    const reint = unEvento<Extract<EventoClinico, { tipo: "REINTUBACION" }>>({ tipo: "REINTUBACION", via: "TET", calibre: "7.5", fijacionCm: "22", motivo: "Edema laríngeo post extubación", hora: "14:00", registradoEn: "2026-11-24T17:00:00.000Z" });
    expect(narrarEventos([reint], [ext, reint], [], 60).join(" ")).toMatch(/reintubación a las 14:00 hrs con TOT N° 7,5 a 22 cm de arcada dental, por edema laríngeo post extubación/);
    expect(describirEvento(reint, [ext, reint])).toMatch(/· Edema laríngeo post extubación$/);
  });
});

describe("correcciones de hora de coordinación (26-nov-2026)", async () => {
  const { sinAnulados, estadoProno } = await import("./eventos");
  const { eventoParaRce } = await import("./para-rce");
  const { unEvento, unEpisodio } = await import("./fixtures");
  const prono = unEvento({ id: "p1", tipo: "INICIO_PRONO", hora: "00:00", registradoEn: "2026-11-13T03:00:00.000Z" } as never);
  const supino = unEvento({ id: "s1", tipo: "SUPINACION", hora: "12:00", registradoEn: "2026-11-13T15:00:00.000Z" } as never);
  const corr = (id: string, en: string, registradoEn: string, extra = {}) => unEvento({ id, tipo: "CORRECCION_EVENTO", corrigeId: "s1", en, motivo: "se supinó antes", registradoEn, ...extra } as never);
  it("la hora corregida manda en el cálculo de horas de prono y la marca no se ve", () => {
    const ahora = new Date("2026-11-13T20:00:00.000Z");
    expect(estadoProno(sinAnulados([prono, supino]), ahora).horasAcumuladas).toBe(12);
    const ev = sinAnulados([prono, supino, corr("c1", "2026-11-13T11:00:00.000Z", "2026-11-13T16:00:00.000Z")]);
    expect(ev.map((e) => e.id)).toEqual(["p1", "s1"]);
    expect(estadoProno(ev, ahora).horasAcumuladas).toBe(8);
  });
  it("vale la última corrección", () => {
    const ev = sinAnulados([prono, supino, corr("c2", "2026-11-13T12:00:00.000Z", "2026-11-13T17:00:00.000Z"), corr("c1", "2026-11-13T11:00:00.000Z", "2026-11-13T16:00:00.000Z")]);
    expect(ev.find((e) => e.id === "s1")?.registradoEn).toBe("2026-11-13T12:00:00.000Z");
  });
  it("la del celular va al RCE; la que vino del RCE no se le devuelve; la nota de la entrega no sale", () => {
    const ep = unEpisodio({ cama: "UCI-03" } as never);
    expect(eventoParaRce(corr("c1", "2026-11-13T11:00:00.000Z", "2026-11-13T16:00:00.000Z"), ep)?.evento).toBe("CORRECCION");
    expect(eventoParaRce(corr("c3", "2026-11-13T11:00:00.000Z", "2026-11-13T16:00:00.000Z", { origen: "RCE" }), ep)).toBeNull();
    // 30-nov-2026 (Diego: «que llegue pre-rellenado»): lo anotado al recibir ahora viaja al RCE como anotación del turno.
    expect(eventoParaRce(unEvento({ tipo: "NOTA_ENTREGA", texto: "pendiente GSA" } as never), ep)).toMatchObject({ evento: "NOTA_ENTREGA", datos: { descripcion: "pendiente GSA" } });
  });
});
