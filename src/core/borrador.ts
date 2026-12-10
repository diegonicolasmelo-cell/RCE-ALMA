/**
 * Borrador de control: estado del formulario, regla anti-sesgo y validacion.
 *
 * REGLA ANTI-SESGO (informe 3.A)
 * Lo que se lee de un monitor o del ventilador NACE EN BLANCO en cada control:
 * signos vitales, y lo que el paciente realmente hace (FR total, Vt espirado,
 * presiones). Lo que es un AJUSTE que el kinesiologo cambia deliberadamente
 * (modalidad, FR/Vt/flujo/TI/presion programados, PEEP, FiO2) y las infusiones
 * en curso se HEREDAN, para no tipear de nuevo.
 *
 * La escala de conciencia (SAS o vigilia) es una evaluacion, no un ajuste: nace
 * en blanco, como la kine y la terapia fisica.
 *
 * El borrador usa `string` porque "" (campo sin tocar) y 0 (valor medido igual
 * a cero) son clinicamente distintos y no deben colapsar.
 */

import { CAMPOS_POR_MODALIDAD, ETIQUETA_MODALIDAD, INFUSIONES, MODALIDAD_POR_DISPOSITIVO, RANGOS_CONTROL, conSoporte, hayAspectoDeSecreciones, modalidadPermitida, pideMusculaturaAccesoria, transicionSoporte } from "./catalogos";
import { momentoDeEvaluacion } from "./evaluaciones";
import { esViaAereaArtificial } from "./fisiologia";
import { dosisDeEscalon, sedoanalgesiaActiva } from "./infusiones";
import { kineRespiratoriaPermitida } from "./apk";
import { CAMPOS_VENT } from "./tipos";
import type {
  AspectoSecreciones,
  Deglucion,
  EficienciaTos,
  CampoVent,
  CantidadSecreciones,
  Control,
  EquipoEnSala,
  Episodio,
  EventoClinico,
  EstadoTerapiaFisica,
  EstadoVigilia,
  IdInfusion,
  Glasgow,
  Infusiones,
  Medicion,
  Modalidad,
  MotivoExtubacionSinPve,
  MonitoreoEpisodio,
  Neuromonitoreo,
  ReologiaSecreciones,
  Uuid,
  ValidacionApk,
  ValorSas,
  Ventilacion,
  ViaAerea
} from "./tipos";

export const CAMPOS_VITALES = ["fc", "spo2", "pas", "pad"] as const;
export type CampoVital = (typeof CAMPOS_VITALES)[number];

/** Ajustes del ventilador. */
export const CAMPOS_VENT_PROGRAMADOS: readonly CampoVent[] = [
  "frProgramada",
  "vtProgramado",
  "flujo",
  "ti",
  "presion",
  "peep",
  "fio2",
  "temperatura",
  "presionMax"
];

/** Lo que hace el paciente: nace en blanco, se lee del monitor. */
export const CAMPOS_VENT_OBSERVADOS: readonly CampoVent[] = [
  "frTotal",
  "vtEspirado",
  "pPico",
  "pPlateau",
  "pMedia",
  "autoPeep",
  "volMinuto",
  "fuga",
  "ie",
  "compliance",
  "pOclusion"
];

export interface BorradorInfusion {
  activa: boolean;
  /** Escalon 1-6 como texto, o "" */
  escalon: string;
  dosis: string;
  /** Dosis libre en lugar de escalon. Siempre true si el farmaco no tiene escalones. */
  libre: boolean;
}

export interface BorradorControl {
  episodioId: Uuid;
  rutAutor: string;
  esControlApoyo: boolean;

  fc: string;
  spo2: string;
  pas: string;
  pad: string;

  modalidad: Modalidad;
  /**
   * Extubación desde el modo (Diego, 28-nov-2026): con TOT se elige un modo de vía aérea natural y el control
   * pasa a ser la monitorización inmediata post extubación. Solo la programada FUERA de protocolo se registra
   * aquí (con su motivo del protocolo de weaning); la con protocolo va por la PVE.
   */
  /** `conPve` (7-dic-2026): extubación tras una PVE superada, por protocolo: sin motivo. */
  extubar?: { readonly motivo: MotivoExtubacionSinPve | ""; readonly hora: string; readonly conPve?: boolean } | null;
  /**
   * Intubación desde el modo (Diego, 10-dic-2026: «en el control, de NRC a ACVC se asume intubación y debería
   * anotar ese evento»): con vía natural se elige un modo de TOT y, al guardar, se registra la intubación (o la
   * reintubación, si ya se retiró la vía en el episodio) con su tubo, y el control queda como su monitorización.
   */
  intubar?: { readonly calibre: string; readonly cm: string; readonly hora: string } | null;
  /**
   * Hora REAL (HH:mm) de la desvinculacion o reconexion que deduce el cambio de modo
   * respecto del control anterior. Puede ser antes del control; "" = la de ahora.
   */
  horaEvento: string;
  /** Hora REAL (HH:mm) del control: puede ser unos minutos antes de guardarlo. "" = la de ahora. */
  horaControl: string;
  asincronico: boolean;
  /** Uso de musculatura accesoria (CNAF). Observacion del momento: nace en blanco. */
  musculaturaAccesoria: boolean | null;
  vent: Record<CampoVent, string>;

  infusiones: Record<IdInfusion, BorradorInfusion>;
  sas: ValorSas | null;
  vigilia: EstadoVigilia | null;
  /** Se registra aunque haya sedacion. Los tres componentes o ninguno. */
  glasgow: { ocular: Glasgow["ocular"] | null; verbal: Glasgow["verbal"] | null; motora: Glasgow["motora"] | null };
  /** S5Q 0 a 5, como texto. Nace en blanco. */
  s5q: string;

  /** Neuromonitoreo: solo lo que el episodio tiene activo. Nace en blanco. */
  neuro: { etco2: string; pic: string; dveAltura: string; dveAbierta: boolean | null };
  /** Equipos de la sala: se heredan del episodio; un cambio genera un evento. */
  equipos: readonly EquipoEnSala[];

  /** Auscultacion y secreciones: evaluaciones, nacen en blanco. */
  auscultacion: string;
  aspecto: AspectoSecreciones | null;
  reologia: ReologiaSecreciones | null;
  cantidad: CantidadSecreciones | null;
  /** Manejo de secreciones: evaluacion, nace en blanco. */
  tos: EficienciaTos | null;
  flujoPicoTos: string;
  deglucion: Deglucion | null;
  testAzul: "POSITIVO" | "NEGATIVO" | null;

  terapiaFisica: EstadoTerapiaFisica | null;
  actividades: string[];
  ims: string;
  motivoContraindicacion: string | null;

  observaciones: string;
}

export function infusionVacia(id: IdInfusion): BorradorInfusion {
  const def = INFUSIONES.find((i) => i.id === id);
  // Siempre por dosis: el escalon no se guarda, lo interpreta la sabana desde la dosis.
  void def;
  return { activa: false, escalon: "", dosis: "", libre: true };
}

function textoDe(v: Medicion | undefined): string {
  return v === null || v === undefined ? "" : String(v);
}

/** "" -> null. Un 0 escrito a proposito se conserva como 0. Acepta coma decimal. */
export function medicionDe(texto: string): Medicion {
  const t = texto.trim();
  if (t === "") return null;
  const n = Number(t.replace(",", "."));
  return Number.isFinite(n) ? n : null;
}

/**
 * Crea el borrador de un control nuevo. De `ultimo` se hereda SOLO el estado
 * continuo (ajustes del ventilador, infusiones); nunca una lectura de monitor
 * ni una evaluacion.
 */
export function crearBorradorNuevoControl(
  episodio: Episodio,
  ultimo: Control | null,
  rutAutor: string,
  eventos: readonly EventoClinico[] = []
): BorradorControl {
  const artificial = esViaAereaArtificial(episodio.viaAereaActual);
  // Tras extubar o decanular, el control parte en el modo con que quedo el paciente (CNAF,
  // VMNI, O2): ese evento es posterior al ultimo control.
  const retiro = [...eventos]
    .filter((e): e is Extract<EventoClinico, { tipo: "EXTUBACION_PROGRAMADA" | "AUTOEXTUBACION" | "DECANULACION" }> =>
      e.tipo === "EXTUBACION_PROGRAMADA" || e.tipo === "AUTOEXTUBACION" || e.tipo === "DECANULACION")
    .filter((e) => !ultimo || e.registradoEn > ultimo.registradoEn)
    .sort((a, b) => a.registradoEn.localeCompare(b.registradoEn))
    .at(-1);
  const deRetiro = retiro ? MODALIDAD_POR_DISPOSITIVO[retiro.dispositivo] : null;
  // Si no, el modo se hereda solo si corresponde a la via aerea de hoy. Si no hay control
  // anterior (ingreso) o recien se intubo, con via artificial parte en volumen control (ACVC).
  const heredada = ultimo?.ventilacion.modalidad ?? null;
  const modalidad: Modalidad =
    deRetiro && modalidadPermitida(deRetiro, episodio.viaAereaActual) ? deRetiro
      : heredada && modalidadPermitida(heredada, episodio.viaAereaActual) ? heredada
        : artificial ? "ACVC" : "CNAF";

  const vent = Object.fromEntries(CAMPOS_VENT.map((c) => [c, ""])) as Record<CampoVent, string>;
  // Solo el modo y la FiO2 se heredan. El resto de los ajustes nace en blanco: se repite con
  // "Usar lo anterior" (sugerirAnterior) o se escribe, pero nunca queda pre-rellenado.
  // Con un dispositivo nuevo (recien extubado) la FiO2 del ventilador ya no vale.
  if (ultimo && !retiro) vent.fio2 = textoDe(ultimo.ventilacion.fio2);
  if (modalidad === "AIRE_AMBIENTE") vent.fio2 = FIO2_AIRE_AMBIENTE;

  const infusiones = Object.fromEntries(
    INFUSIONES.map((def) => {
      const previa = ultimo?.infusiones[def.id];
      const b: BorradorInfusion =
        previa && previa.dosis > 0
          ? { activa: true, escalon: "", dosis: String(previa.dosis), libre: true }
          : infusionVacia(def.id);
      return [def.id, b];
    })
  ) as Record<IdInfusion, BorradorInfusion>;

  return {
    episodioId: episodio.id,
    rutAutor,
    esControlApoyo: episodio.rutTitular !== rutAutor,

    fc: "",
    spo2: "",
    pas: "",
    pad: "",

    modalidad,
    horaEvento: "",
    horaControl: "",
    // La asincronia es una observacion del momento: no se hereda.
    asincronico: false,
    musculaturaAccesoria: null,
    vent,

    infusiones,
    sas: null,
    vigilia: null,
    glasgow: { ocular: null, verbal: null, motora: null },
    s5q: "",
    neuro: { etco2: "", pic: "", dveAltura: "", dveAbierta: null },
    equipos: episodio.equipos,

    auscultacion: "",
    aspecto: null,
    reologia: null,
    cantidad: null,
    tos: null,
    flujoPicoTos: "",
    deglucion: null,
    testAzul: null,

    terapiaFisica: null,
    actividades: [],
    ims: "",
    motivoContraindicacion: null,

    observaciones: ""
  };
}

// ---------------------------------------------------------------------------
// Transformaciones puras del borrador
// ---------------------------------------------------------------------------

/** FiO2 del aire ambiente (%), la que se anota sola al elegir ese modo. */
export const FIO2_AIRE_AMBIENTE = "21";

/**
 * Aire ambiente anota sola la FiO2 en 21 %. Al salir de aire ambiente ese 21 se borra (si nadie
 * lo cambio), para que el modo nuevo pida su FiO2 real y no herede la del aire.
 */
export function cambiarModalidad(b: BorradorControl, modalidad: Modalidad): BorradorControl {
  const fio2 =
    modalidad === "AIRE_AMBIENTE" ? FIO2_AIRE_AMBIENTE
      // Naricera: la FiO2 del dispositivo anterior no vale; se estima con el flujo, o queda en blanco.
      : CON_FIO2_ESTIMADA.includes(modalidad) && b.modalidad !== modalidad ? fio2Estimada(modalidad, b.vent.flujo)
        : b.modalidad === "AIRE_AMBIENTE" && b.vent.fio2.trim() === FIO2_AIRE_AMBIENTE ? ""
          : b.vent.fio2;
  return { ...b, modalidad, vent: { ...b.vent, fio2 }, asincronico: conSoporte(modalidad) ? b.asincronico : false };
}

/**
 * FiO2 estimada de la naricera: 21 % + 4 % por cada L/min, de 1 a 6 L/min (24 a 45 %).
 * Fuera de ese rango, o sin flujo, devuelve "" (no se estima).
 */
export function fio2Naricera(flujo: string): string {
  const l = medicionDe(flujo);
  return l !== null && l >= 1 && l <= 6 ? String(Math.round(21 + 4 * l)) : "";
}

/** Dispositivos de O2 cuya FiO2 se estima con el flujo (y se puede corregir a mano). */
export const CON_FIO2_ESTIMADA: readonly Modalidad[] = ["O2_NARICERA", "O2_MASCARILLA", "O2_RESERVORIO"];

/**
 * FiO2 estimada por dispositivo (8-dic-2026, Álvaro: «incluir L y FiO2 automático»). Las tablas de siempre:
 *  · naricera: 21 + 4 por L/min (1 a 6 L);
 *  · mascarilla simple: 5 L 40 %, 6 L 45 %, 7 L 50 %, 8 L 55 %, 9-10 L 60 %;
 *  · mascarilla con reservorio: 6 L 60 % y 10 % más por litro, hasta 95 % (6 a 10 L).
 * Fuera del rango del dispositivo devuelve "" (no se estima).
 */
export function fio2Estimada(modalidad: Modalidad | null, flujo: string): string {
  const l = medicionDe(flujo);
  if (l === null) return "";
  if (modalidad === "O2_NARICERA") return fio2Naricera(flujo);
  if (modalidad === "O2_MASCARILLA") return l >= 5 && l <= 10 ? String(Math.min(60, Math.round(40 + 5 * (l - 5)))) : "";
  if (modalidad === "O2_RESERVORIO") return l >= 6 && l <= 10 ? String(Math.min(95, Math.round(60 + 10 * (l - 6)))) : "";
  return "";
}

/**
 * Escribe una casilla de la ventilacion. En naricera, al cambiar el flujo la FiO2 se re-estima,
 * salvo que alguien la haya escrito a mano (es decir, si no esta vacia ni es la estimada del flujo anterior).
 */
export function editarVent(b: BorradorControl, campo: CampoVent, valor: string): BorradorControl {
  const vent = { ...b.vent, [campo]: valor };
  if (CON_FIO2_ESTIMADA.includes(b.modalidad) && campo === "flujo") {
    const actual = b.vent.fio2.trim();
    if (actual === "" || actual === fio2Estimada(b.modalidad, b.vent.flujo)) vent.fio2 = fio2Estimada(b.modalidad, valor);
  }
  return { ...b, vent };
}

/** Iniciar: un sedante con escalones parte en la dosis del escalon 1 (se titula con ▲ / ▼). */
export function iniciarInfusion(b: BorradorControl, id: IdInfusion): BorradorControl {
  const d1 = dosisDeEscalon(id, 1);
  const x = b.infusiones[id];
  return { ...b, infusiones: { ...b.infusiones, [id]: { ...x, activa: true, libre: true, escalon: "", dosis: x.dosis || (d1 === null ? "" : String(d1)) } } };
}

export function suspenderInfusion(b: BorradorControl, id: IdInfusion): BorradorControl {
  const libre = infusionVacia(id).libre;
  return { ...b, infusiones: { ...b.infusiones, [id]: { activa: false, escalon: "", dosis: "", libre } } };
}

export function alternarDosisLibre(b: BorradorControl, id: IdInfusion): BorradorControl {
  const x = b.infusiones[id];
  // Sin escalones definidos, la dosis libre es la unica opcion.
  if (infusionVacia(id).libre) return b;
  return { ...b, infusiones: { ...b.infusiones, [id]: { ...x, libre: !x.libre, escalon: "", dosis: "" } } };
}

/** Dosis efectiva de una infusion del borrador: del escalon o libre. `null` si falta. */
export function dosisEfectiva(id: IdInfusion, x: BorradorInfusion): number | null {
  if (x.libre) return medicionDe(x.dosis);
  const esc = medicionDe(x.escalon);
  return esc === null ? null : dosisDeEscalon(id, esc);
}

// ---------------------------------------------------------------------------
// Validacion
// ---------------------------------------------------------------------------

export interface ProblemaBorrador {
  /** Identificador del campo o bloque con el problema. */
  readonly campo: string;
  readonly mensaje: string;
}

export interface ContextoValidacion {
  /** APK vigente del turno para este episodio, o null si no hay. */
  readonly apkVigente: ValidacionApk | null;
  /** Via aerea vigente: decide que modos se pueden guardar. */
  readonly viaAerea?: ViaAerea;
  /** Modo del control anterior: si cambia el soporte, la hora del evento debe ser valida. */
  readonly modalidadAnterior?: Modalidad | null;
  readonly ahora?: Date;
}

const ETIQUETA_VITAL: Readonly<Record<CampoVital, string>> = {
  fc: "FC",
  spo2: "SpO₂",
  pas: "PAS",
  pad: "PAD"
};

/** Lista lo que falta para poder guardar. Vacia = se puede guardar. */
export function validarBorrador(b: BorradorControl, ctx: ContextoValidacion): readonly ProblemaBorrador[] {
  const problemas: ProblemaBorrador[] = [];
  const falta = (campo: string, mensaje: string): void => {
    problemas.push({ campo, mensaje });
  };

  for (const c of CAMPOS_VITALES) {
    if (medicionDe(b[c]) === null) falta(c, ETIQUETA_VITAL[c]);
  }
  if (b.extubar && !b.extubar.conPve && !b.extubar.motivo) falta("extubar", "Motivo de la extubación sin protocolo");
  if (b.intubar && !b.intubar.calibre.trim()) falta("intubar", "N° del tubo de la intubación");
  // Valores imposibles (24-nov-2026): casi siempre un dato escrito en la casilla equivocada (un Vt en la FR).
  const fuera = (campo: string, etiqueta: string, unidad: string, v: number | null): void => {
    const r = RANGOS_CONTROL[campo];
    if (v === null || !r || (v >= r[0] && v <= r[1])) return;
    falta(campo, `${etiqueta} ${String(v).replace(".", ",")}${unidad ? " " + unidad : ""} no es posible (entre ${r[0]} y ${r[1]}): revisa si quedó en la casilla equivocada`);
  };
  for (const c of CAMPOS_VITALES) fuera(c, ETIQUETA_VITAL[c], "", medicionDe(b[c]));
  for (const d of CAMPOS_POR_MODALIDAD[b.modalidad]) fuera(d.campo, d.etiqueta, d.unidad, medicionDe(b.vent[d.campo]));
  if (medicionDe(b.vent.frTotal) === null) falta("frTotal", "FR total");
  // En CNAF (tambien por TQT) la temperatura del humidificador es parte de la programacion: se pide.
  if ((b.modalidad === "CNAF" || b.modalidad === "CNAF_TQT") && medicionDe(b.vent.temperatura) === null) falta("temperatura", "temperatura de la CNAF");
  if (ctx.viaAerea && !modalidadPermitida(b.modalidad, ctx.viaAerea)) {
    falta("modalidad", `un modo que corresponda a la vía aérea (${ETIQUETA_MODALIDAD[b.modalidad]} no se usa con ${ctx.viaAerea === "NATURAL" ? "vía aérea natural" : ctx.viaAerea})`);
  }
  if (b.horaControl.trim() !== "" && !momentoDeEvaluacion(b.horaControl, ctx.ahora ?? new Date())) {
    falta("horaControl", "la hora real del control (de las últimas 12 horas)");
  }
  if (ctx.viaAerea) {
    const tr = transicionSoporte(ctx.modalidadAnterior ?? null, b.modalidad, ctx.viaAerea);
    if (tr && b.horaEvento.trim() !== "" && !momentoDeEvaluacion(b.horaEvento, ctx.ahora ?? new Date())) {
      falta("horaEvento", `la hora real de la ${tr.tipo === "DESVINCULACION" ? "desvinculación" : "reconexión"} (de las últimas 12 horas)`);
    }
  }

  const sedada = sedoanalgesiaActivaEnBorrador(b);
  if (sedada && b.sas === null) falta("sas", "SAS");
  if (!sedada && b.vigilia === null) falta("vigilia", "estado de vigilia");

  for (const def of INFUSIONES) {
    const x = b.infusiones[def.id];
    if (x.activa && dosisEfectiva(def.id, x) === null) {
      falta(`infusion:${def.id}`, `${def.nombre}: ${x.libre ? "dosis" : "escalón"}`);
    }
  }

  const g = b.glasgow;
  const nGlasgow = [g.ocular, g.verbal, g.motora].filter((x) => x !== null).length;
  if (nGlasgow > 0 && nGlasgow < 3) falta("glasgow", "Glasgow completo (O, V y M)");


  // Cada control es una atencion: exige la APK firmada por quien guarda, valida para todo su turno.
  if (!kineRespiratoriaPermitida(ctx.apkVigente)) {
    falta("apk", "la APK no cumple: la kinesiterapia respiratoria queda diferida");
  } else if (ctx.apkVigente === null) {
    falta("apk", "firmar la APK");
  }

  return problemas;
}

/** Sedoanalgesia activa segun lo que hay en el borrador (para decidir SAS vs vigilia). */
export function sedoanalgesiaActivaEnBorrador(b: BorradorControl): boolean {
  const sedantes: Infusiones = Object.fromEntries(
    INFUSIONES.filter((d) => d.grupo === "SEDANTE" && b.infusiones[d.id].activa).map((d) => [d.id, { dosis: 1, escalon: null }])
  );
  return sedoanalgesiaActiva(sedantes);
}

// ---------------------------------------------------------------------------
// Materializacion
// ---------------------------------------------------------------------------

export interface DatosMaterializacion {
  readonly id: Uuid;
  readonly numero: number;
  readonly ahora: Date;
  /** Via aerea vigente del episodio. El control la observa; no es editable en rutina. */
  readonly viaAerea: ViaAerea;
  /** Monitoreo activo del episodio: define que campos de neuromonitoreo se guardan. */
  readonly monitoreo: MonitoreoEpisodio;
  readonly corrige?: Uuid | null;
}

/** Convierte el borrador en un Control inmutable. Asume que `validarBorrador` no reporta problemas. */
export function materializarControl(b: BorradorControl, datos: DatosMaterializacion): Control {
  const aplica = new Set(CAMPOS_POR_MODALIDAD[b.modalidad].map((d) => d.campo));
  const campo = (c: CampoVent): Medicion => (aplica.has(c) ? medicionDe(b.vent[c]) : null);

  const ventilacion: Ventilacion = {
    modalidad: b.modalidad,
    asincronico: conSoporte(b.modalidad) ? b.asincronico : false,
    frProgramada: campo("frProgramada"),
    vtProgramado: campo("vtProgramado"),
    flujo: campo("flujo"),
    ti: campo("ti"),
    presion: campo("presion"),
    peep: campo("peep"),
    fio2: campo("fio2"),
    frTotal: campo("frTotal"),
    vtEspirado: campo("vtEspirado"),
    pPico: campo("pPico"),
    pPlateau: campo("pPlateau"),
    pMedia: campo("pMedia"),
    autoPeep: campo("autoPeep"),
    temperatura: campo("temperatura"),
    fuga: campo("fuga"),
    presionMax: campo("presionMax"),
    musculaturaAccesoria: pideMusculaturaAccesoria(b.modalidad) ? b.musculaturaAccesoria : null,
    volMinuto: campo("volMinuto"),
    ie: campo("ie"),
    compliance: campo("compliance"),
    pOclusion: campo("pOclusion")
  };

  const m = datos.monitoreo;
  const neuro: Neuromonitoreo | null =
    m.capnografia || m.pic || m.dve
      ? {
          etco2: m.capnografia ? medicionDe(b.neuro.etco2) : null,
          pic: m.pic ? medicionDe(b.neuro.pic) : null,
          dveAlturaCmH2O: m.dve ? medicionDe(b.neuro.dveAltura) : null,
          dveAbierta: m.dve ? b.neuro.dveAbierta : null
        }
      : null;
  const glasgow: Glasgow | null =
    b.glasgow.ocular !== null && b.glasgow.verbal !== null && b.glasgow.motora !== null
      ? { ocular: b.glasgow.ocular, verbal: b.glasgow.verbal, motora: b.glasgow.motora }
      : null;

  const infusiones: Record<string, { dosis: number; escalon: number | null }> = {};
  for (const def of INFUSIONES) {
    const x = b.infusiones[def.id];
    if (!x.activa) continue;
    const dosis = dosisEfectiva(def.id, x);
    if (dosis === null) continue;
    infusiones[def.id] = { dosis, escalon: x.libre ? null : medicionDe(x.escalon) };
  }

  const sedada = sedoanalgesiaActivaEnBorrador(b);
  const tf = b.terapiaFisica ?? "NO";

  const hora = `${String(datos.ahora.getHours()).padStart(2, "0")}:${String(datos.ahora.getMinutes()).padStart(2, "0")}`;

  return {
    id: datos.id,
    episodioId: b.episodioId,
    numero: datos.numero,
    hora,
    registradoEn: datos.ahora.toISOString(),
    rutAutor: b.rutAutor,
    esControlApoyo: b.esControlApoyo,
    corrige: datos.corrige ?? null,

    fc: medicionDe(b.fc),
    pas: medicionDe(b.pas),
    pad: medicionDe(b.pad),
    spo2: medicionDe(b.spo2),

    viaAerea: datos.viaAerea,
    ventilacion,
    esfuerzo: null,
    neuro,

    infusiones,
    sas: sedada ? b.sas : null,
    vigilia: sedada ? null : b.vigilia,
    glasgow,
    s5q: medicionDe(b.s5q),

    kineResp: {
      auscultacion: b.auscultacion.trim(),
      aspecto: b.aspecto,
      // Reologia y cantidad solo tienen sentido si hay secreciones.
      reologia: hayAspectoDeSecreciones(b.aspecto) ? b.reologia : null,
      cantidad: hayAspectoDeSecreciones(b.aspecto) ? b.cantidad : null,
      tos: b.tos,
      flujoPicoTos: medicionDe(b.flujoPicoTos),
      deglucion: b.deglucion,
      testAzul: b.testAzul ?? null
    },
    terapiaFisica: {
      estado: tf,
      actividades: tf === "REALIZADA" ? [...b.actividades] : [],
      ims: tf === "REALIZADA" ? medicionDe(b.ims) : null,
      motivoContraindicacion: tf === "CONTRAINDICADA" ? b.motivoContraindicacion : null
    },
    observaciones: b.observaciones.trim()
  };
}

/**
 * Un borrador guardado por una version anterior de la app puede no traer los campos
 * nuevos (y traer otros que ya no existen). Se completa con la base recien creada para
 * esa cama: nunca debe romper la pantalla.
 */
export function completarBorrador(guardado: Partial<BorradorControl> | undefined | null, base: BorradorControl): BorradorControl {
  if (!guardado) return base;
  const g = guardado as Partial<BorradorControl> & Record<string, unknown>;
  const infusiones = { ...base.infusiones };
  for (const id of Object.keys(base.infusiones) as (keyof typeof infusiones)[]) {
    const x = g.infusiones?.[id];
    if (x && typeof x === "object") infusiones[id] = { ...base.infusiones[id], ...x };
  }
  const limpio: BorradorControl = {
    ...base,
    ...(g as Partial<BorradorControl>),
    vent: { ...base.vent, ...(g.vent ?? {}) },
    infusiones,
    glasgow: { ...base.glasgow, ...(g.glasgow ?? {}) },
    neuro: { ...base.neuro, ...(g.neuro ?? {}) },
    auscultacion: typeof g.auscultacion === "string" ? g.auscultacion : Array.isArray(g.auscultacion) ? (g.auscultacion as string[]).join(", ") : base.auscultacion,
    actividades: Array.isArray(g.actividades) ? g.actividades : base.actividades
  };
  // Campos que ya no existen en el modelo.
  const sobrante = limpio as unknown as Record<string, unknown>;
  delete sobrante["kineRealizada"];
  delete sobrante["aspiracion"];
  return limpio;
}

/** Ajustes programados (menos FiO2, que ya se hereda) en que el control anterior puede sugerir algo. */
const CAMPOS_SUGERIBLES: readonly CampoVent[] = CAMPOS_VENT_PROGRAMADOS.filter((c) => c !== "fio2");

/**
 * Campos programados vacios que el control anterior puede rellenar. Solo vale si la
 * modalidad es la misma: los ajustes de otro modo no se pueden "repetir".
 */
export function camposSugeribles(b: BorradorControl, ultimo: Control | null): CampoVent[] {
  if (!ultimo || ultimo.ventilacion.modalidad !== b.modalidad) return [];
  const aplica = new Set(CAMPOS_POR_MODALIDAD[b.modalidad].map((d) => d.campo));
  return CAMPOS_SUGERIBLES.filter((c) => aplica.has(c) && b.vent[c].trim() === "" && ultimo.ventilacion[c] !== null);
}

/**
 * I:E del control anterior cuando la ventilacion programada no cambio (Diego, 26-nov-2026: «si el Vt, el
 * flujo, el TI y la FR son los mismos, el I:E deberia venir prellenado»). Devuelve el texto a poner, o
 * null si algun ajuste que define el I:E cambio, falta, o el modo es otro.
 */
const CAMPOS_DEFINEN_IE: readonly CampoVent[] = ["frProgramada", "vtProgramado", "flujo", "ti", "presion"];
export function ieDelAnterior(b: BorradorControl, ultimo: Control | null): string | null {
  if (!ultimo || ultimo.ventilacion.modalidad !== b.modalidad) return null;
  const previo = ultimo.ventilacion.ie;
  if (previo === null || previo === undefined || !(previo > 0)) return null;
  const aplica = new Set(CAMPOS_POR_MODALIDAD[b.modalidad].map((d) => d.campo));
  if (!aplica.has("ie")) return null;
  const define = CAMPOS_DEFINEN_IE.filter((c) => aplica.has(c));
  if (!define.includes("frProgramada")) return null;
  for (const c of define) {
    const ahora = medicionDe(b.vent[c]);
    const antes = ultimo.ventilacion[c];
    if (ahora === null || antes === null || antes === undefined || ahora !== antes) return null;
  }
  return textoDe(previo);
}

/** "Usar lo anterior": rellena SOLO los casilleros programados que siguen vacios. */
export function sugerirAnterior(b: BorradorControl, ultimo: Control | null): BorradorControl {
  const campos = camposSugeribles(b, ultimo);
  if (!ultimo || campos.length === 0) return b;
  const vent = { ...b.vent };
  for (const c of campos) vent[c] = textoDe(ultimo.ventilacion[c]);
  return { ...b, vent };
}

/**
 * El control inmediato post extubación anotado en la PVE, como un control normal (Diego, 28-nov-2026: «al
 * hacer la PVE no quedaba monitorización»). Parte del borrador de siempre (el modo con que quedó el paciente,
 * la FiO2 heredada) y le pone lo que se anotó: FC, FR, SpO2, FiO2 y Glasgow. Queda ligado a la extubación.
 */
export function controlDesdePostExtub(
  episodio: Episodio,
  ultimo: Control | null,
  eventos: readonly EventoClinico[],
  rutAutor: string,
  anotado: { readonly fc: number | null; readonly fr: number | null; readonly spo2: number | null; readonly fio2: number | null; readonly glasgow?: { ocular: number; verbal: number; motora: number } | null },
  datos: DatosMaterializacion,
  extubacionId: Uuid | null
): Control {
  const b = crearBorradorNuevoControl(episodio, ultimo, rutAutor, eventos);
  const t = (n: number | null): string => (n === null || n === undefined ? "" : String(n));
  const vent = { ...b.vent, frTotal: t(anotado.fr), ...(anotado.fio2 !== null ? { fio2: t(anotado.fio2) } : {}) };
  const glasgow = anotado.glasgow ? { ocular: anotado.glasgow.ocular, verbal: anotado.glasgow.verbal, motora: anotado.glasgow.motora } : b.glasgow;
  const c = materializarControl({ ...b, fc: t(anotado.fc), spo2: t(anotado.spo2), vent, glasgow } as BorradorControl, datos);
  return extubacionId ? { ...c, eventoId: extubacionId } : c;
}
