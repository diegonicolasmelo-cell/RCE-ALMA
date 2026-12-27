import { create } from "zustand";
import { altasSinReflejo, ALTA_DESDE_RCE, DUPLICADO_CERRADO, camaRce, equiposDeLaCama, isoDeLocal, rangoDeEdad, reflejoDelRce } from "@core/index";
import type { CamaCensoRce, Episodio, EventoClinico } from "@core/index";
import type { Repositorio } from "../datos/repositorio";
import type { BaseLocal } from "../datos/db";
import { leerMeta } from "../datos/db";

/**
 * Aplica en el celular lo que el RCE hizo (28-nov-2026): ingresos, altas, cambios de cama y de vía aérea.
 * Solo lo hace un perfil que escribe (el médico no sube nada). Las dudas (un paciente del celular que no
 * calza con el del RCE en esa cama) no se resuelven solas: quedan aquí para preguntarlas en la tarjeta.
 */
interface EstadoReflejo {
  /** episodioId → la cama del censo con la que no calza (para preguntar «¿es el mismo?»). */
  dudas: ReadonlyMap<string, CamaCensoRce>;
  /** Cama → hora del alta dada aquí que el RCE todavía no refleja. */
  altas: ReadonlyMap<string, string>;
  poner: (d: ReadonlyMap<string, CamaCensoRce>, altas: ReadonlyMap<string, string>) => void;
}
export const useReflejoRce = create<EstadoReflejo>((set) => ({ dudas: new Map(), altas: new Map(), poner: (dudas, altas) => set({ dudas, altas }) }));

export async function aplicarReflejoRce(censo: readonly CamaCensoRce[], repo: Repositorio, db: BaseLocal, ahora: Date): Promise<number> {
  // 6-dic-2026 (duplicados en las camas): un celular recién instalado, o con la caché borrada, aún no bajó los
  // episodios del servidor; si reflejaba antes, creaba un `rce-<pid>` por cama aunque el paciente ya tuviera el suyo,
  // y ese repetido viajaba a todos los teléfonos. Se refleja solo después de la primera bajada completa.
  if ((await leerMeta<number>(db, "ultimaLectura")) === undefined) return 0;
  const episodios = await db.episodios.toArray();
  const ultimos = [...new Map(episodios.map((e) => [e.id, e] as const)).values()];
  const todosEv = await db.eventos.toArray();
  const porEp = new Map<string, EventoClinico[]>();
  for (const e of todosEv) { const l = porEp.get(e.episodioId); if (l) l.push(e); else porEp.set(e.episodioId, [e]); }
  const acciones = reflejoDelRce(censo, ultimos, camaRce, (id) => porEp.get(id) ?? [], ahora);
  const dudas = new Map<string, CamaCensoRce>();
  let hechas = 0;
  // 1-dic-2026: cada guardado parte de la ficha ACTUAL, no de la que se leyó al empezar. Antes, si el RCE movía
  // de cama a un paciente y además traía su vía o sus metas, el segundo guardado lo devolvía a la cama vieja.
  const fresco = async (ep: Episodio): Promise<Episodio> => (await db.episodios.get(ep.id)) ?? ep;
  for (const a of acciones) {
    if (a.tipo === "PREGUNTAR") { dudas.set(a.ep.id, a.cama); continue; }
    if (a.tipo === "VINCULAR") await repo.guardarEpisodio({ ...(await fresco(a.ep)), pidRce: a.pid });
    else if (a.tipo === "MOVER") await repo.guardarEpisodio({ ...(await fresco(a.ep)), cama: a.cama });
    else if (a.tipo === "VIA") await repo.guardarEpisodio({ ...(await fresco(a.ep)), viaAereaActual: a.via, calibreVia: a.calibre, fijacionCm: a.cm, viaDesde: a.desde });
    else if (a.tipo === "METAS") await repo.guardarEpisodio({ ...(await fresco(a.ep)), metas: a.metas, ...(a.metas.fase ? { faseClinica: a.metas.fase } : {}) });
    else if (a.tipo === "DATOS_VIA") await repo.guardarEpisodio({ ...(await fresco(a.ep)), calibreVia: a.calibre, fijacionCm: a.cm, tipoCanula: a.tipoCanula, diasViaPrevios: a.diasPrevios });
    else if (a.tipo === "REACTIVAR") await repo.deshacerAlta(a.ep.id, a.cama);
    else if (a.tipo === "EGRESAR") await repo.darAlta(a.ep.id, "ALTA", ALTA_DESDE_RCE);
    else if (a.tipo === "DUPLICADOS") {
      // 6-dic-2026: queda el que tiene más registros (a igualdad, el original y no el `rce-<pid>`); los vacíos se
      // cierran (no van al RCE ni cuentan como egreso). Si dos tienen registros, no se borra nada: se une a mano.
      const conteo = async (id: string): Promise<number> => {
        const [nc, na] = await Promise.all([db.controles.where("episodioId").equals(id).count(), db.apk.where("episodioId").equals(id).count()]);
        return nc + na + (porEp.get(id) ?? []).filter((e) => !("origen" in e && e.origen === "RCE")).length;
      };
      const n = new Map<string, number>();
      for (const e of a.eps) n.set(e.id, await conteo(e.id));
      const orden = [...a.eps].sort((x, y) => (n.get(y.id)! - n.get(x.id)!) || (Number(x.id.startsWith("rce-")) - Number(y.id.startsWith("rce-"))) || (x.ingresadoEn ?? "").localeCompare(y.ingresadoEn ?? ""));
      const queda = orden[0]!;
      for (const e of orden.slice(1)) if (n.get(e.id) === 0) await repo.darAlta(e.id, "ALTA", DUPLICADO_CERRADO);
      if (queda.pidRce !== a.pid) await repo.guardarEpisodio({ ...(await fresco(queda)), pidRce: a.pid });
    }
    else if (a.tipo === "FILTRO") {
      // Id fijo por cama, elemento y fecha: en todos los teléfonos es el mismo evento (no se duplica).
      const base = { id: `rce-f-${a.ep.pidRce ?? a.ep.id}-${a.elemento}-${a.fecha}`, episodioId: a.ep.id, hora: `${String(ahora.getHours()).padStart(2, "0")}:${String(ahora.getMinutes()).padStart(2, "0")}`,
        registradoEn: ahora.toISOString(), rutAutor: "", comentario: "Fecha de etiqueta registrada en el RCE", sinControl: true, fechaEtiqueta: a.fecha, origen: "RCE" as const };
      if (await db.eventos.get(base.id)) continue;
      await repo.registrarEvento(a.elemento === "HME" ? { ...base, tipo: "CAMBIO_HMEF" } : { ...base, tipo: "CAMBIO_FILTRO", elemento: a.elemento });
    }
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
  useReflejoRce.getState().poner(dudas, altasSinReflejo(censo, await db.episodios.toArray(), ahora));
  return hechas;
}
