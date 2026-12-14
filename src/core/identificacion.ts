import { validarRut } from "./sinapse";

/**
 * RUT obligatorio mientras el paciente esté hospitalizado (Manuel, 13-dic-2026). En NN, o sin RUT chileno, el código de
 * paciente o el número de ficha. La misma regla vive en el servidor: `falta_identificacion` (rce/logica/camas.py).
 */

/** Un código o ficha lleva algún número: «NN» o «S/N» no distinguen a un paciente de otro. */
export const codigoIdentifica = (codigo: string): boolean => /[1-9]/.test(codigo);

/** Lo que falta para poder ingresar, en palabras; o null si está. */
export function faltaIdentificacion(rut: string, codigo: string): string | null {
  if (rut.trim()) return validarRut(rut) ? null : "Revisa el RUT: el dígito verificador no cuadra.";
  if (codigoIdentifica(codigo)) return null;
  return codigo.trim()
    ? "El código de paciente o número de ficha tiene que llevar números: «NN» no distingue a un paciente de otro."
    : "Falta el RUT. Si es NN o no tiene RUT chileno, escribe su código de paciente o número de ficha.";
}
