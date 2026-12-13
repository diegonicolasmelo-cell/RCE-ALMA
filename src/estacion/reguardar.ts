import type { Episodio } from "@core/index";
import type { BaseLocal } from "../datos/db";
import type { Repositorio } from "../datos/repositorio";

/** ¿La pestaña está a la vista? En segundo plano la copia de las fichas puede estar atrasada. */
export const aLaVista = (): boolean => document.visibilityState === "visible";

/**
 * Cambios del propio PC en la ficha de un EGRESADO (huella, constancia de la hoja). Guardar una ficha la sube entera con
 * la hora de ahora: desde una copia atrasada puede revivir a quien ya egresó, o pisar datos de otro equipo. Por eso va
 * solo con la pestaña a la vista, recién leído el servidor, desde la ficha que quedó en la base y sin versiones suyas por
 * subir; y nunca de un paciente en cama, porque un celular sin señal pudo darle el alta.
 *
 * `cambio` corre dentro de la transacción: solo puede esperar a la base. null: no hay nada que cambiar.
 */
export async function reguardarEgresados(
  db: BaseLocal,
  repo: Repositorio,
  ids: readonly string[],
  cambio: (ep: Episodio) => Promise<Episodio | null> | Episodio | null,
  visible: () => boolean = aLaVista
): Promise<void> {
  if (ids.length === 0 || !visible() || (await repo.sync.traer()).error !== null) return;
  for (const id of ids) {
    if (!visible()) return;
    await db.transaction("rw", [db.episodios, db.controles, db.eventos, db.apk, db.cola, db.meta], async () => {
      const ep = await db.episodios.get(id);
      if (!ep || ep.activo) return;
      if ((await db.cola.filter((e) => e.tipo === "episodio" && e.payload["episodioId"] === id).count()) > 0) return;
      const nuevo = await cambio(ep);
      if (nuevo) await repo.guardarEpisodio(nuevo);
    });
  }
}
