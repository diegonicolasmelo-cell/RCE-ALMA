/**
 * FiO₂ con flechas ▲ ▼ (Diego, 9-dic-2026): «21, 24, 25, 26, 28, 30, 35, 40… de a 5 hasta 100,
 * con flechas como las dosis de las drogas». Escribirla a mano sigue permitido (FiO₂ 32, 45…):
 * la flecha lleva al peldaño siguiente o anterior desde lo que haya escrito.
 */

export const ESCALERA_FIO2: readonly number[] = [21, 24, 25, 26, 28, 30, ...Array.from({ length: 14 }, (_, i) => 35 + i * 5)];

/** El peldaño siguiente (▲) o anterior (▼) desde lo escrito. Vacío: ▲ parte en 21. */
export function titularFio2(actual: string, sentido: 1 | -1): string {
  const n = Number(String(actual).replace(",", "."));
  const x = String(actual).trim() !== "" && Number.isFinite(n) ? n : null;
  const primero = ESCALERA_FIO2[0]!, ultimo = ESCALERA_FIO2[ESCALERA_FIO2.length - 1]!;
  if (x === null) return String(primero);
  if (sentido === 1) return String(ESCALERA_FIO2.find((p) => p > x) ?? Math.max(x, ultimo));
  return String([...ESCALERA_FIO2].reverse().find((p) => p < x) ?? Math.min(x, primero));
}
