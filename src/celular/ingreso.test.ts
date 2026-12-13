import { describe, expect, it } from "vitest";
import {
  correoEscrito, esperaOtroCodigo, pasoInicial, pedidoVigente, revisarCodigo, revisarPrimeraVez, textoErrorCodigo,
  textoErrorIngreso, textoErrorPrimeraVez
} from "./ingreso";

const bien = { correo: " Kine.Dos@inventado.test ", temporal: "123456", nueva: "clave-inventada", repetida: "clave-inventada" };

describe("ingreso con correo y contraseña (Django)", () => {
  it("toma el correo escrito, limpio; un nombre no es un correo", () => {
    expect(correoEscrito(bien.correo)).toBe("kine.dos@inventado.test");
    for (const x of ["", "Kine Dos", "kine@", "a b@inventado.test", "kine@inventado"]) expect(correoEscrito(x)).toBeNull();
  });

  it("revisa el formulario de la primera vez antes de mandarlo", () => {
    expect(revisarPrimeraVez(bien)).toBeNull();
    expect(revisarPrimeraVez({ ...bien, correo: "Kine Dos" })).toMatch(/correo completo/);
    expect(revisarPrimeraVez({ ...bien, temporal: " " })).toMatch(/PIN temporal/);
    expect(revisarPrimeraVez({ ...bien, nueva: "1234567", repetida: "1234567" })).toMatch(/8 caracteres/);
    expect(revisarPrimeraVez({ ...bien, repetida: "otra-inventada" })).toMatch(/no coinciden/);
    expect(revisarPrimeraVez({ ...bien, temporal: "12345678", nueva: "12345678", repetida: "12345678" })).toMatch(/PIN temporal/);
  });

  it("no dice si el correo existe: el mismo texto para correo y contraseña malos", () => {
    expect(textoErrorIngreso("PIN_INCORRECTO")).toBe(textoErrorIngreso("USUARIO_NO_ENCONTRADO"));
    expect(textoErrorPrimeraVez("PIN_ACTUAL_INCORRECTO")).toBe(textoErrorPrimeraVez("USUARIO_NO_ENCONTRADO"));
    expect(textoErrorIngreso("PIN_INCORRECTO")).toContain("«Es mi primera vez»");
  });
});

describe("código por correo", () => {
  const AHORA = 1_800_000_000_000;
  const pedido = { correo: "kine.dos@inventado.test", en: AHORA, destino: "https://django.inventado.test" };

  it("solo aparece si el servidor dice que envía códigos; apagado, ocupado o sin respuesta queda el PIN de siempre", () => {
    expect(pasoInicial("CORREO_INVALIDO", null)).toBe("pedir");
    for (const r of ["ACCION_DESCONOCIDA", "SIN_CONEXION", "OCUPADO_REINTENTAR", "PUERTA_CERRADA", null]) expect(pasoInicial(r, null)).toBe("pin");
  });

  it("quien ya pidió uno vuelve a escribirlo, aunque no haya señal; si lo apagaron, no", () => {
    for (const r of ["CORREO_INVALIDO", "SIN_CONEXION", null]) expect(pasoInicial(r, pedido)).toBe("codigo");
    expect(pasoInicial("ACCION_DESCONOCIDA", pedido)).toBe("pin");
  });

  it("recuerda el pedido 30 minutos, para el mismo servidor y la misma persona", () => {
    const vale = (x: unknown, correo = "", min = 1, destino: string | null = pedido.destino) => pedidoVigente(x, destino, correo, AHORA + min * 60_000) !== null;
    expect(vale(pedido)).toBe(true);
    expect(vale(pedido, pedido.correo, 29)).toBe(true);
    expect(vale(pedido, "", 30)).toBe(false);
    expect(vale(pedido, "", -5)).toBe(false);
    expect(vale(pedido, "otra@inventado.test")).toBe(false);
    expect(vale(pedido, "", 1, "https://otro.inventado.test")).toBe(false);
    for (const x of [undefined, null, {}, { correo: 1, en: AHORA }]) expect(vale(x)).toBe(false);
  });

  it("deja pedir otro a los 2 minutos", () => {
    expect(esperaOtroCodigo(AHORA, AHORA)).toBe("2:00");
    expect(esperaOtroCodigo(AHORA, AHORA + 55_000)).toBe("1:05");
    expect(esperaOtroCodigo(AHORA, AHORA + 120_000)).toBeNull();
  });

  it("revisa antes de mandar y acepta el código con espacios", () => {
    const d = { codigo: " 0123 4567 ", nueva: "clave-inventada", repetida: "clave-inventada" };
    expect(revisarCodigo(d)).toBeNull();
    for (const codigo of ["", "1234567", "123456789", "1234567a"]) expect(revisarCodigo({ ...d, codigo })).toMatch(/8 números/);
    expect(revisarCodigo({ ...d, nueva: "corta", repetida: "corta" })).toMatch(/8 caracteres/);
    expect(revisarCodigo({ ...d, repetida: "otra" })).toMatch(/no coinciden/);
    expect(revisarCodigo({ ...d, nueva: "01234567", repetida: "01234567" })).toMatch(/no puede ser el código/);
  });

  it("un código que no sirve se dice de una sola forma", () => {
    expect(textoErrorCodigo("CODIGO_INCORRECTO")).toBe("El código no es correcto o ya venció. Pide otro.");
    expect(textoErrorCodigo("OCUPADO_REINTENTAR")).toMatch(/Espera unos minutos/);
  });
});
