import { describe, expect, it } from "vitest";
import { f, iso, PACIENTE, reg } from "./prueba-util";
import { serieTemperatura, totales } from "./sumas";
import { CONFIG_POR_DEFECTO } from "./tipos";

const c = CONFIG_POR_DEFECTO;
const ahora = f(8, 15); // turno dia del 8

describe("totales", () => {
  const tres = [
    reg({ id: "a", ml: 100, horaControl: iso(8, 9) }),
    reg({ id: "b", ml: 200, horaControl: iso(8, 11) }),
    reg({ id: "c", ml: 350, horaControl: iso(8, 14) })
  ];

  it("tres diuresis de 100, 200 y 350 en el turno suman 650", () => {
    const t = totales(tres, PACIENTE, ahora, c);
    expect(t.turno.ml).toBe(650);
    expect(t.turno.porClase.DIURESIS).toBe(650);
    expect(t.turno.porClase.VOMITO).toBe(0);
    expect(t.dia.ml).toBe(650);
    expect(t.ingreso.ml).toBe(650);
  });

  it("una deposicion sin medir se cuenta aparte y no cambia los mL", () => {
    const t = totales(
      [...tres, reg({ id: "d", clase: "DEPOSICION", ml: null, noMedida: "abundante", horaControl: iso(8, 12) })],
      PACIENTE, ahora, c
    );
    expect(t.turno.sinMedir.DEPOSICION).toBe(1);
    expect(t.turno.ml).toBe(650);
    expect(t.turno.porClase.DEPOSICION).toBe(0);
  });

  it("corregir 350 a 150 deja 450", () => {
    const t = totales([...tres, reg({ id: "c2", corrige: "c", ml: 150, horaControl: iso(8, 14) })], PACIENTE, ahora, c);
    expect(t.turno.ml).toBe(450);
  });

  it("una anulacion se descuenta", () => {
    const t = totales(
      [...tres, reg({ id: "x", corrige: "b", anulado: true, ml: null, motivo: "otra cama", horaControl: iso(8, 11) })],
      PACIENTE, ahora, c
    );
    expect(t.turno.ml).toBe(450);
  });

  it("cadena de dos correcciones: vale la ultima", () => {
    const t = totales([
      ...tres,
      reg({ id: "c2", corrige: "c", ml: 150 }),
      reg({ id: "c3", corrige: "c2", ml: 50 })
    ], PACIENTE, ahora, c);
    expect(t.turno.ml).toBe(350);
  });

  it("dos correcciones rivales: vale la de recibidoEn mayor, sin suma doble", () => {
    const t = totales([
      ...tres,
      reg({ id: "c2", corrige: "c", ml: 150, recibidoEn: iso(8, 14, 30) }),
      reg({ id: "c3", corrige: "c", ml: 10, recibidoEn: iso(8, 14, 20) })
    ], PACIENTE, ahora, c);
    expect(t.turno.ml).toBe(450);
  });

  it("FOCO 2: dos telefonos sin señal corrigen el mismo registro; vale la ultima recibida y no hay suma doble", () => {
    const original = reg({ id: "c", ml: 350, horaControl: iso(8, 14), recibidoEn: iso(8, 14, 1) });
    // Antes de subir, ninguna de las dos tiene recibidoEn: se elige una sola (por id), nunca ambas.
    const sinSubir = totales([
      original,
      reg({ id: "tel-a", corrige: "c", ml: 150, horaControl: iso(8, 14) }),
      reg({ id: "tel-b", corrige: "c", ml: 250, horaControl: iso(8, 14) })
    ], PACIENTE, ahora, c);
    expect([150, 250]).toContain(sinSubir.turno.ml);
    // El servidor recibio primero la de tel-b y despues la de tel-a: vale tel-a.
    const subidas = totales([
      original,
      reg({ id: "tel-a", corrige: "c", ml: 150, horaControl: iso(8, 14), recibidoEn: iso(8, 14, 40) }),
      reg({ id: "tel-b", corrige: "c", ml: 250, horaControl: iso(8, 14), recibidoEn: iso(8, 14, 30) })
    ], PACIENTE, ahora, c);
    expect(subidas.turno.ml).toBe(150);
  });

  it("FOCO 1: con ahora 08:10, un registro de las 07:50 no entra en turno ni dia, si en ingreso", () => {
    const t = totales([reg({ id: "n", ml: 300, horaControl: iso(8, 7, 50) })], PACIENTE, f(8, 8, 10), c);
    expect(t.turno.ml).toBe(0);
    expect(t.dia.ml).toBe(0);
    expect(t.ingreso.ml).toBe(300);
  });

  it("un registro anterior a p.ingreso no suma en ingreso", () => {
    const t = totales([reg({ id: "v", ml: 500, horaControl: iso(5, 13) })], PACIENTE, ahora, c);
    expect(t.ingreso.ml).toBe(0);
  });

  it("el dia de balance incluye la noche anterior a las 08:00 pero no el dia previo", () => {
    const regs = [
      reg({ id: "d1", ml: 100, horaControl: iso(7, 10) }),   // dia del 7
      reg({ id: "n1", ml: 200, horaControl: iso(8, 2) }),    // noche del 7
      reg({ id: "n2", ml: 300, horaControl: iso(7, 22) })    // noche del 7
    ];
    const t = totales(regs, PACIENTE, f(8, 2, 10), c);
    expect(t.turno.ml).toBe(500);
    expect(t.dia.ml).toBe(600);
  });

  it("solo suma al paciente pedido, las temperaturas no suman", () => {
    const t = totales([
      reg({ id: "o", pid: "pid-02", ml: 900 }),
      reg({ id: "t", tipo: "TEMPERATURA", tempC: 38.2, clase: null, ml: null })
    ], PACIENTE, ahora, c);
    expect(t.ingreso.ml).toBe(0);
  });

  it("no suma ante la duda: ml no entero, ml <= 0, o pérdida con ml y noMedida a la vez", () => {
    const t = totales([
      reg({ id: "q1", ml: 10.5 }),
      reg({ id: "q2", ml: 0 }),
      reg({ id: "q3", ml: -20 }),
      reg({ id: "q4", ml: 80, noMedida: "aprox" })
    ], PACIENTE, ahora, c);
    expect(t.turno.ml).toBe(0);
    expect(t.turno.sinMedir.DIURESIS).toBe(1); // solo q4, que se declara sin medir
  });

  it("los totales van en cero (no null) cuando no hay perdidas: es una suma, no una medicion", () => {
    const t = totales([], PACIENTE, ahora, c);
    expect(t.turno.ml).toBe(0);
    expect(Object.values(t.dia.sinMedir).every((n) => n === 0)).toBe(true);
  });

  it("revisar no suma", () => {
    // R5: el servidor no sabe de quien es el control; no se suma a nadie.
    const t = totales([reg({ id: "r", ml: 300, horaControl: iso(8, 12), revisar: true })], PACIENTE, ahora, c);
    expect(t.turno.ml).toBe(0);
    expect(t.dia.ml).toBe(0);
    expect(t.ingreso.ml).toBe(0);
    // Una anulacion a revisar SI reemplaza a su original (650 -> 450): revisar se filtra despues de la vigencia.
    // Ella misma no suma nada.
    const conAnulacion = totales(
      [...tres, reg({ id: "x", corrige: "b", anulado: true, ml: null, motivo: "otra cama", revisar: true })],
      PACIENTE, ahora, c
    );
    expect(conAnulacion.turno.ml).toBe(450);
  });
});

describe("serieTemperatura", () => {
  it("devuelve temperaturas vigentes en el rango, ordenadas", () => {
    const regs = [
      reg({ id: "t2", tipo: "TEMPERATURA", clase: null, ml: null, tempC: 38.0, horaControl: iso(8, 12) }),
      reg({ id: "t1", tipo: "TEMPERATURA", clase: null, ml: null, tempC: 37.1, horaControl: iso(8, 9) }),
      reg({ id: "t1b", tipo: "TEMPERATURA", clase: null, ml: null, tempC: 36.9, corrige: "t1", horaControl: iso(8, 9) }),
      reg({ id: "t0", tipo: "TEMPERATURA", clase: null, ml: null, tempC: 36.5, horaControl: iso(6, 9) }),
      reg({ id: "p", ml: 300 })
    ];
    const s = serieTemperatura(regs, f(7, 15), f(8, 15));
    expect(s.map((x) => x.tempC)).toEqual([36.9, 38.0]);
    expect(s[0]?.t).toEqual(f(8, 9));
  });

  it("revisar no dibuja temperatura", () => {
    const regs = [
      reg({ id: "t1", tipo: "TEMPERATURA", clase: null, ml: null, tempC: 37.1, horaControl: iso(8, 9) }),
      reg({ id: "t2", tipo: "TEMPERATURA", clase: null, ml: null, tempC: 39.5, horaControl: iso(8, 12), revisar: true })
    ];
    expect(serieTemperatura(regs, f(7, 15), f(8, 15)).map((x) => x.tempC)).toEqual([37.1]);
  });
});
