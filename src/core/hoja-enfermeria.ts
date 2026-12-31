/**
 * Hoja de pacientes de la jefatura de enfermería (30-dic-2026, Manuel): una fila por cama ocupada, carta vertical y en
 * blanco y negro; las 18 camas caben en una página. Función pura: recibe las filas ya armadas y devuelve HTML autocontenido. A diferencia de la lista del
 * médico, esta SÍ lleva RUT (si el RCE lo mandó). Lo que falta sale en blanco para completarlo con lápiz.
 */
export interface FilaHojaEnfermeria {
  readonly cama: string;
  readonly dia: number | null;
  readonly nombre: string;
  readonly rut: string;
  readonly diagnostico: string;
  readonly aislamiento: string;
  readonly kpc: string;
  readonly cvc: boolean;
  readonly cup: boolean;
  readonly vmi: boolean;
  readonly tens: string;
  readonly enf: string;
}

const esc = (t: string): string => t.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
const oFalta = (etiqueta: string, valor: string): string => (valor ? esc(valor) : `<span class="falta">${etiqueta}:</span>`);
// Dibujado y no «✓»: sin esa letra en el equipo, se imprimía un cuadro vacío, que se lee como «no tiene».
const VISTO = '<svg class="visto" role="img" aria-label="Sí" viewBox="0 0 16 16" width="16" height="16"><path d="M2 9l4 4 8-10" fill="none" stroke="#000" stroke-width="2.4"/></svg>';
const marca = (si: boolean): string => `<td class="c">${si ? VISTO : ""}</td>`;

/** `fecha`: la del día de impresión, «30-12-2026». Va dentro de `thead` para que se repita en cada página. */
export function hojaEnfermeriaHtml(filas: readonly FilaHojaEnfermeria[], fecha: string): string {
  const cuerpo = filas.length
    ? filas.map((f) => `<tr>
<td><b>${esc(f.cama)}</b>${f.dia !== null ? ` · Día ${f.dia}` : ""} · ${oFalta("RUT", f.rut)}
<div class="nombre">${oFalta("Nombre", f.nombre)}</div><div class="dx">${oFalta("Diagnóstico", f.diagnostico)}</div></td>
<td>${esc(f.aislamiento)}</td>
<td class="c">${esc(f.kpc)}</td>
${marca(f.cvc)}${marca(f.cup)}${marca(f.vmi)}
<td>${esc(f.tens)}</td>
<td>${esc(f.enf)}</td>
</tr>`).join("\n")
    : `<tr><td colspan="8">Sin pacientes en la unidad.</td></tr>`;
  return `<!doctype html>
<html lang="es"><head><meta charset="utf-8"><title>Hoja de pacientes UCI ${esc(fecha)}</title>
<style>
@page{size:letter portrait;margin:.3in}
*{box-sizing:border-box}
body{margin:0;background:#fff;color:#000;font-family:Arial,Helvetica,sans-serif;font-size:10px;line-height:1.1}
table{width:calc(100% - 2px);margin:0 1px;border-collapse:collapse;table-layout:fixed}
thead{display:table-header-group}
th,td{border:1px solid #000;padding:2px 4px;vertical-align:middle;text-align:left;overflow-wrap:anywhere}
tbody tr{height:51px}
tr{page-break-inside:avoid;break-inside:avoid}
.cab th{border:0;padding:0 0 5px;font-size:14px;vertical-align:bottom}
.cab .fecha{text-align:right;font-size:13px}
th.c,td.c{text-align:center;padding-left:1px;padding-right:1px}
.visto{display:block;margin:0 auto}
.nombre{font-size:11px;font-weight:700}
.dx{display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:2;overflow:hidden}
.falta{color:#000;font-weight:400;font-size:9px}
</style></head><body>
<table>
<colgroup><col style="width:37%"><col style="width:16%"><col style="width:9%"><col style="width:5%"><col style="width:5%"><col style="width:5%"><col style="width:11.5%"><col style="width:11.5%"></colgroup>
<thead>
<tr class="cab"><th colspan="4">Hoja de pacientes · UCI</th><th colspan="4" class="fecha">${esc(fecha)}</th></tr>
<tr><th>Paciente</th><th>Tipo de aislamiento</th><th class="c">KPC</th><th class="c">CVC</th><th class="c">CUP</th><th class="c">VMI</th><th>TENS</th><th>Enf.</th></tr>
</thead>
<tbody>
${cuerpo}
</tbody>
</table>
</body></html>`;
}
