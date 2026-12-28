/**
 * Repositorio: unico punto de escritura y lectura de datos clinicos.
 *
 * Cada escritura guarda localmente y encola para subir en UNA transaccion, de
 * modo que nunca queda un dato guardado sin su subida pendiente (ni al reves).
 */

import { aplicarEventoAEpisodio, usoPorModo, equiposDeLaCama, equiposDelTraslado, eventosAutomaticosDelControl, sinAnulados } from "@core/index";
import { camasPruebaVisibles, esCamaPrueba, juntarPorCama, normalizarControl, esControlRepetido, sinControlesRepetidos, conAjustesRce } from "@core/index";
import type { CamaJuntada } from "@core/index";
import type { Control, Episodio, EventoClinico, MotivoEgreso, ValidacionApk } from "@core/index";
import { borrarMeta } from "./db";
import type { AltaEnCola, BaseLocal } from "./db";
import { filaDeApk, filaDeControl, filaDeEpisodio, filaDeEvento } from "./nube";
import type { FilaNube } from "./nube";
import { CLAVE_ALTA_NO_ENVIADA } from "./sync";
import type { Sincronizador } from "./sync";

export class Repositorio {
  constructor(
    readonly db: BaseLocal,
    readonly sync: Sincronizador,
    private readonly ahora: () => Date = () => new Date()
  ) {}

  private tablas() {
    return [this.db.episodios, this.db.controles, this.db.eventos, this.db.apk, this.db.cola, this.db.meta];
  }

  /** Guarda una version nueva del episodio. Devuelve la fila para encolarla. */
  private async poner(e: Episodio): Promise<FilaNube> {
    const t = this.ahora();
    await this.db.episodios.put(e);
    await this.sync.marcarVersionLocal(e.id, t.toISOString());
    return filaDeEpisodio(e, t.getTime(), t);
  }

  async guardarEpisodio(e: Episodio): Promise<void> {
    await this.db.transaction("rw", this.tablas(), async () => {
      await this.sync.encolar([await this.poner(e)]);
    });
  }

  /** Devuelve los eventos que se registraron solos con el control (suspensión de sedación o BNM). */
  async guardarControl(c: Control): Promise<readonly EventoClinico[]> {
    return this.db.transaction("rw", this.tablas(), async () => {
      const auto: EventoClinico[] = [];
      // 8-dic-2026: un toque de más a «Guardar» no deja otra copia del mismo control (core/repetidos.ts).
      const yaEstan = (await this.db.controles.where("episodioId").equals(c.episodioId).toArray()).map(normalizarControl);
      if (yaEstan.some((p) => esControlRepetido(p, normalizarControl(c)))) return auto;
      await this.db.controles.add(c);
      const filas: FilaNube[] = [filaDeControl(c)];
      // Suspensión de sedación y de BNM: se registran solas al guardar el control (23-nov-2026).
      const previos = (await this.db.controles.where("episodioId").equals(c.episodioId).toArray()).map(normalizarControl);
      for (const ev of eventosAutomaticosDelControl(normalizarControl(c), previos)) {
        if (await this.db.eventos.get(ev.id)) continue;
        await this.db.eventos.add(ev);
        filas.push(filaDeEvento(ev));
        auto.push(ev);
      }
      // El uso del equipo sigue al modo (2-dic-2026): con VM, VNI o CNAF queda en uso el equipo de ese modo.
      const epc = await this.db.episodios.get(c.episodioId);
      if (epc && epc.equipos.length) {
        const eq = usoPorModo(epc.equipos, epc.viaAereaActual, c.ventilacion.modalidad);
        if (eq !== epc.equipos) {
          const ev: EventoClinico = { id: `auto-eq-${c.id}`, episodioId: epc.id, hora: c.registradoEn.slice(11, 16), registradoEn: c.registradoEn, rutAutor: c.rutAutor, comentario: "El equipo en uso sigue al modo ventilatorio", tipo: "CAMBIO_EQUIPOS", equipos: eq } as EventoClinico;
          if (!(await this.db.eventos.get(ev.id))) {
            await this.db.eventos.add(ev);
            filas.push(filaDeEvento(ev));
            filas.push(await this.poner({ ...epc, equipos: eq }));
            auto.push(ev);
          }
        }
      }
      await this.sync.encolar(filas);
      return auto;
    });
  }

  /**
   * Registra un evento y aplica su efecto sobre la via aerea del episodio, todo
   * en una transaccion. Devuelve el episodio resultante.
   */
  async registrarEvento(evento: EventoClinico): Promise<Episodio | null> {
    return this.db.transaction("rw", this.tablas(), async () => {
      let ev = evento;
      // Los equipos viven en la cama: al cambiarse, el paciente toma los de la cama nueva.
      if (ev.tipo === "TRASLADO_CAMA" && !ev.equiposNuevos) {
        const actual = await this.db.episodios.get(ev.episodioId);
        const nueva = equiposDeLaCama(ev.hasta, await this.db.episodios.toArray(), await this.db.eventos.toArray());
        ev = { ...ev, ...equiposDelTraslado(actual?.equipos ?? [], nueva) };
      }
      await this.db.eventos.add(ev);
      const filas: FilaNube[] = [filaDeEvento(ev)];
      const ep = await this.db.episodios.get(ev.episodioId);
      let resultado: Episodio | null = ep ?? null;
      if (ep) {
        const nuevo = aplicarEventoAEpisodio(ep, ev);
        if (nuevo !== ep) {
          filas.push(await this.poner(nuevo));
          resultado = nuevo;
        }
      }
      await this.sync.encolar(filas);
      return resultado;
    });
  }

  async firmarApk(a: ValidacionApk): Promise<void> {
    await this.db.transaction("rw", this.tablas(), async () => {
      await this.db.apk.add(a);
      await this.sync.encolar([filaDeApk(a)]);
    });
  }

  /** El semaforo "Transcrito": dice que se copio la evolucion, no que ALMA la recibio. */
  async marcarTranscrito(episodioId: string, hora: string, transcrito = true): Promise<void> {
    await this.db.transaction("rw", this.tablas(), async () => {
      const ep = await this.db.episodios.get(episodioId);
      if (!ep) return;
      await this.sync.encolar([await this.poner({ ...ep, transcritoAlma: transcrito, horaTranscripcion: transcrito ? hora : null })]);
    });
  }

  /**
   * `rce`: el paciente del RCE que se tenia a la vista y quien da el alta. Con eso el egreso sale tambien por la cola, y
   * llega al RCE aunque ahora no haya senal. Sin eso (altas que vienen del RCE, duplicados cerrados) no se manda nada.
   */
  async darAlta(episodioId: string, motivo: MotivoEgreso, destino?: string, rce?: AltaEnCola): Promise<void> {
    await this.db.transaction("rw", this.tablas(), async () => {
      const ep = await this.db.episodios.get(episodioId);
      if (!ep) return;
      const fila = await this.poner({ ...ep, activo: false, egreso: { motivo, en: this.ahora().toISOString(), ...(destino ? { destino } : {}) } });
      await this.sync.encolar([rce?.pid ? { ...fila, alta: rce } : fila]);
      await borrarMeta(this.db, CLAVE_ALTA_NO_ENVIADA + episodioId);
    });
  }

  /**
   * Deshace un alta reciente: el episodio vuelve a estar activo, sin egreso (la Estacion valida el plazo).
   * `cama`: la que tiene hoy en el RCE. `altaEn`: el alta que se quiso deshacer; si mientras tanto llegó otra, no se toca.
   * Devuelve si se deshizo.
   */
  async deshacerAlta(episodioId: string, cama?: string, altaEn?: string): Promise<boolean> {
    return this.db.transaction("rw", this.tablas(), async () => {
      const ep = await this.db.episodios.get(episodioId);
      if (!ep || ep.activo || (altaEn !== undefined && ep.egreso?.en !== altaEn)) return false;
      await this.sync.altaResuelta(episodioId);   // deshecha: la cola ya no pide su egreso
      const { egreso: _egreso, ...sinEgreso } = ep;
      await this.sync.encolar([await this.poner({ ...sinEgreso, activo: true, ...(cama ? { cama } : {}) })]);
      return true;
    });
  }

  // ---- lectura ----

  /**
   * Las camas ocupadas, una vez cada una y con todos los registros de su paciente (juntarPorCama): lo que
   * muestran la lista de camas, la hoja de registro, el control y la vista del medico.
   */
  async camasActivas(): Promise<CamaJuntada<Episodio, Control, EventoClinico, ValidacionApk>[]> {
    const eps = await this.episodiosActivos();
    return juntarPorCama(await Promise.all(eps.map(async (ep) => ({ ep, controles: await this.controlesDe(ep.id), eventos: await this.eventosDe(ep.id), apks: await this.apkDe(ep.id) }))));
  }

  async episodiosActivos(): Promise<readonly Episodio[]> {
    const todos = await this.db.episodios.toArray();
    // Las camas de prueba solo existen para quien las ve (Diego, 23-nov-2026).
    return todos.filter((e) => e.activo && (camasPruebaVisibles() || !esCamaPrueba(e.cama))).sort((a, b) => a.cama.localeCompare(b.cama, "es", { numeric: true }));
  }

  async controlesDe(episodioId: string): Promise<readonly Control[]> {
    const [c, ev] = await Promise.all([this.db.controles.where("episodioId").equals(episodioId).toArray(), this.db.eventos.where("episodioId").equals(episodioId).toArray()]);
    // Las copias que ya se guardaron por un toque doble (antes del 8-dic-2026) no se muestran.
    // Lo que Coordinación anuló o corrigió en el PC (8-dic-2026) vale aquí también.
    return conAjustesRce(sinControlesRepetidos(c.map(normalizarControl).sort((a, b) => a.registradoEn.localeCompare(b.registradoEn))), ev);
  }

  async eventosDe(episodioId: string): Promise<readonly EventoClinico[]> {
    const e = await this.db.eventos.where("episodioId").equals(episodioId).toArray();
    // Lo anulado por coordinación no cuenta en ninguna pantalla ni cifra.
    return sinAnulados(e).slice().sort((a, b) => a.registradoEn.localeCompare(b.registradoEn));
  }

  async apkDe(episodioId: string): Promise<readonly ValidacionApk[]> {
    return this.db.apk.where("episodioId").equals(episodioId).toArray();
  }

  /** Todo lo que registro una persona (controles, eventos y APK), para su paisaje de logros. */
  async registrosDe(autor: string): Promise<{ controles: readonly Control[]; eventos: readonly EventoClinico[]; apks: readonly ValidacionApk[] }> {
    const [controles, eventos, apks] = await Promise.all([
      this.db.controles.filter((c) => c.rutAutor === autor).toArray(),
      this.db.eventos.filter((e) => e.rutAutor === autor).toArray(),
      this.db.apk.filter((a) => a.rutAutor === autor).toArray()
    ]);
    return { controles, eventos, apks };
  }
}
