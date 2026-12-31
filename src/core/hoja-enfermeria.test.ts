import { describe, expect, it } from "vitest";
import { hojaEnfermeriaHtml } from "./hoja-enfermeria";

const fila = { cama: "Cama 3", dia: 6, nombre: "Paciente <Prueba>", rut: "11.111.111-1", diagnostico: "Dx & prueba", aislamiento: "Contacto", kpc: "N/A", cvc: true, cup: false, vmi: true, tens: "Ana", enf: "Luis" };

describe("Hoja de pacientes de enfermería", () => {
  it("lleva los datos de la fila, escapados", () => {
    const h = hojaEnfermeriaHtml([fila], "30-12-2026");
    for (const t of ["Cama 3", "Día 6", "Paciente &lt;Prueba&gt;", "11.111.111-1", "Dx &amp; prueba", "Contacto", "N/A", "Ana", "Luis"]) expect(h).toContain(t);
    expect(h.match(/<svg class="visto"/g)).toHaveLength(2);
  });
  it("la fecha va a la derecha y dentro del encabezado que se repite en cada página", () => {
    const thead = hojaEnfermeriaHtml([fila], "30-12-2026").match(/<thead>[\s\S]*<\/thead>/)![0];
    expect(thead).toContain('class="fecha">30-12-2026<');
    expect(thead).toContain("Tipo de aislamiento");
  });
  it("lo que falta queda para el lápiz, sin inventar datos", () => {
    const h = hojaEnfermeriaHtml([{ ...fila, dia: null, nombre: "", rut: "", diagnostico: "", kpc: "", cvc: false, vmi: false }], "30-12-2026");
    for (const t of ["Nombre:", "RUT:", "Diagnóstico:"]) expect(h).toContain(t);
    expect(h).not.toContain("<svg");
    expect(h).not.toContain("null");
  });
  it("sin pacientes lo dice", () => expect(hojaEnfermeriaHtml([], "30-12-2026")).toContain("Sin pacientes en la unidad."));
});
