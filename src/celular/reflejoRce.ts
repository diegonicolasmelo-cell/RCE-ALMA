import { create } from "zustand";
import { camaRce, equiposDeLaCama, isoDeLocal, rangoDeEdad, reflejoDelRce } from "@core/index";
import type { CamaCensoRce, Episodio } from "@core/index";
import type { Repositorio } from "../datos/repositorio";
import type { BaseLocal } from "../datos/db";

/**
 * Aplica en el celular lo que el RCE hizo (28-nov-2026): ingresos, altas, cambios de cama y de vía aérea.
 * Solo lo hace un perfil que escribe (el médico no sube nada). Las dudas (un paciente del celular que no
 * calza con el del RCE en esa cama) no se resuelven solas: quedan aquí para preguntarlas en la tarjeta.
 */
interface EstadoReflejo {
  /** episodioId → la cama del censo con la que no calza (para preguntar «¿es el mismo?»). */
  dudas: ReadonlyMap<string, CamaCensoRce>;
  poner: (d: ReadonlyMap<string, CamaCensoRce>) => void;
}
export const useReflejoRce = create<EstadoReflejo>((set) => ({ dudas: new Map(), poner: (dudas) => set({ dudas }) }));

export async function aplicarReflejoRce(censo: readonly CamaCensoRce[], repo: Repositorio, db: BaseLocal, ahora: Date): Promise<number> {
  const episodios = await db.episodios.toArray();
  const ultimos = [...new Map(episodios.map((e) => [e.id, e] as const)).values()];
  const acciones = reflejoDelRce(censo, ultimos, camaRce);
  const dudas = new Map<string, CamaCensoRce>();
  let hechas = 0;
  for (const a of acciones) {
    if (a.tipo === "PREGUNTAR") { dudas.set(a.ep.id, a.cama); continue; }
    if (a.tipo === "VINCULAR") await repo.guardarEpisodio({ ...a.ep, pidRce: a.pid });
    else if (a.tipo === "MOVER") await repo.guardarEpisodio({ ...a.ep, cama: a.cama });
    else if (a.tipo === "VIA") await repo.guardarEpisodio({ ...a.ep, viaAereaActual: a.via, calibreVia: a.calibre, fijacionCm: a.cm, viaDesde: a.desde });
    else if (a.tipo === "EGRESAR") await repo.darAlta(a.ep.id, "ALTA", "Alta registrada en el RCE");
    else if (a.tipo === "CREAR") {
      const c = a.cama;
      const cama = `UCI-${String(c.cama).padStart(2, "0")}`;
      const via = c.va === "TOT" ? "TET" : c.va === "TQT" ? "TQT" : "NATURAL";
      const ingreso = isoDeLocal(c.ingreso) ?? ahora.toISOString();
      const evs = await db.eventos.toArray();
      const ep: Episodio = {
        id: `rce-${c.pid ?? ""}`, cama, pidRce: c.pid ?? "",
        rangoEdad: c.edad !== null && c.edad !== undefined ? rangoDeEdad(c.edad) : null,
        // Sexo y talla del RCE; si allá faltan, valores de partida que el colega corrige (peso ideal).
        sexo: c.sexo === "F" ? "F" : "M", tallaCm: c.talla ?? 170, tallaOrigen: "ESTIMADA",
        categoriaRem: null, viaAereaActual: via, calibreVia: via === "NATURAL" ? null : c.calibre || null, fijacionCm: via === "TET" ? c.cm || null : null,
        viaDesde: isoDeLocal(c.vaDesde) ?? ingreso, diasVM: 0, ingresadoEn: ingreso,
        equipos: equiposDeLaCama(cama, ultimos, evs), monitoreo: { capnografia: false, pic: false, dve: false },
        rutTitular: "", transcritoAlma: false, horaTranscripcion: null, pendienteEntrega: "", activo: true, apkArchivada: null
      };
      await repo.guardarEpisodio(ep);
    }
    hechas++;
  }
  useReflejoRce.getState().poner(dudas);
  return hechas;
}
