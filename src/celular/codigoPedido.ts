import { borrarMeta, guardarMeta, leerMeta } from "../datos/db";
import type { BaseLocal } from "../datos/db";
import { CLAVE_CODIGO_PEDIDO, CODIGO_VIGENCIA_MS, pedidoVigente } from "./ingreso";
import type { CodigoPedido } from "./ingreso";

/**
 * El pedido de código que recuerda el celular (el correo y la hora, nunca el código): sirve para volver a escribirlo si
 * el teléfono cerró la app. Se borra al entrar con cualquier medio y al vencer; con la app cerrada, al abrirla.
 */
let reloj: ReturnType<typeof setTimeout> | undefined;

function borrarAlVencer(db: BaseLocal, en: number): void {
  clearTimeout(reloj);
  reloj = setTimeout(() => void olvidarPedido(db).catch(() => undefined), Math.max(0, en + CODIGO_VIGENCIA_MS - Date.now()));
}

export async function recordarPedido(db: BaseLocal, pedido: CodigoPedido): Promise<void> {
  await guardarMeta(db, CLAVE_CODIGO_PEDIDO, pedido);
  borrarAlVencer(db, pedido.en);
}

export async function olvidarPedido(db: BaseLocal): Promise<void> {
  clearTimeout(reloj);
  await borrarMeta(db, CLAVE_CODIGO_PEDIDO);
}

export async function leerPedido(db: BaseLocal, destino: string | null, correo: string): Promise<CodigoPedido | null> {
  const x = await leerMeta<CodigoPedido>(db, CLAVE_CODIGO_PEDIDO);
  if (x === undefined) return null;
  // Vencido (o ilegible), sea de quien sea.
  if (!pedidoVigente(x, x?.destino ?? null, "")) {
    await olvidarPedido(db);
    return null;
  }
  borrarAlVencer(db, x.en);
  return pedidoVigente(x, destino, correo);
}
