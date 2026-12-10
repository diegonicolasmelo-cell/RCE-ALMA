/**
 * RCE by Kaptus: lo que Kaptus le manda al RCE (enlace inmediato, 22-nov-2026).
 *
 * Kaptus y el RCE son un solo proyecto: Kaptus anota a pie de cama (el teléfono) y el RCE es el
 * escritorio (sábana, evolución para ALMA, cifras). Esto traduce un control o un evento de Kaptus al
 * idioma del RCE: los MISMOS nombres de columna de EVOLUCIONES y sus mismos catálogos de vía aérea,
 * soporte y modo, para que la sábana y el formulario del RCE los lean con una sola regla.
 *
 * Una sola traducción, aquí, con pruebas: el servidor de Kaptus solo reenvía lo que el teléfono armó.
 * Nunca viaja el nombre ni el RUT: cama, hora, datos clínicos y el correo de quien anotó.
 */

import { calcularDerivados, calcularGlasgow } from "./fisiologia";
import { infusionesActivas, semaforoDva } from "./infusiones";
import { calcularPbw } from "./fisiologia";
import { ASPECTOS_SECRECIONES, ESTADOS_VIGILIA, MODALIDAD_POR_DISPOSITIVO } from "./catalogos";
import { etiquetaEquipo } from "./equipos";
import { describirEvento } from "./nota-alma";
import { esReintubacion } from "./eventos";
import { metasADatos } from "./metas";
import { respuestasATexto } from "./pauta-succion";
import type { Control, Episodio, EquipoEnSala, EventoClinico, Modalidad, ValidacionApk, ViaAerea } from "./tipos";

/** Un control o un evento listo para el RCE. */
export interface ItemParaRce {
  readonly id: string;
  readonly tipo: "CONTROL" | "EVENTO";
  /** Número de la cama del RCE (Kaptus «UCI-03» = cama 3). */
  readonly cama: number;
  /** Hora local de lo ocurrido, «yyyy-MM-dd HH:mm». */
  readonly horaToma: string;
  /** Correo de quien lo anotó: el RCE saca la firma de KINESIOLOGOS.EMAIL. */
  readonly autor: string;
  /**
   * Relleno de lo registrado antes de encender el enlace (23-nov-2026): el RCE lo GUARDA para la
   * sábana pero no lo aplica (no mueve camas, equipos ni filtros con datos viejos).
   */
  readonly relleno?: boolean;
  /**
   * El episodio del RCE al que pertenece (1-dic-2026). Con él el RCE no asigna el dato por el NÚMERO de cama:
   * si mientras tanto movieron al paciente en el RCE, lo busca donde esté, y si no lo encuentra lo rechaza.
   */
  readonly pid?: string;
  /** Solo eventos: el código del RCE (EXTUBACION, PVE, KTM…). */
  readonly evento?: string;
  /** Valores simples con los nombres del RCE. */
  readonly datos: Readonly<Record<string, string | number | boolean>>;
  /** Solo controles: el evento que monitoriza, para marcar su columna en la sábana. */
  readonly eventos?: readonly { readonly tipo: string; readonly hora: string }[];
  /**
   * Los equipos de la sala con su nombre («Savina 2», «Meckis 12») y cuál está en uso (23-nov-2026):
   * el RCE pone esos ventiladores en la cama. Kaptus alimenta, el RCE muestra.
   */
  readonly equipos?: readonly { readonly equipo: string; readonly enUso: boolean }[];
}

// Ojo: la llave es «equipo», nunca «nombre» (el servidor de Kaptus rechaza todo lote que traiga «nombre»).
const equiposRce = (l: readonly EquipoEnSala[] | undefined): { equipo: string; enUso: boolean }[] =>
  (l ?? []).map((e) => ({ equipo: etiquetaEquipo(e), enUso: e.enUso }));

const pad = (n: number): string => String(n).padStart(2, "0");
/** «yyyy-MM-dd HH:mm» en hora local. */
export function horaLocal(iso: string): string {
  const d = new Date(iso);
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

/** «UCI-03» → 3. Null si la cama no tiene número. */
export function camaRce(cama: string): number | null {
  const m = /(\d+)\s*$/.exec(cama);
  return m ? Number(m[1]) : null;
}

/** Vía aérea, soporte y modo con los catálogos del RCE (VMAPS del index del RCE). */
export function soporteRce(via: ViaAerea, m: Modalidad, flujoO2: number | null): { va: string; soporte: string; modo: string } {
  const va = via === "TET" ? "TOT" : via === "TQT" ? "TQT" : "Natural";
  const VM = (modo: string) => ({ va, soporte: "VM", modo });
  const O2 = (modo: string) => ({ va, soporte: "Oxigenoterapia/OAF", modo });
  switch (m) {
    case "ACVC": return VM("ACVC");
    case "PCV": return VM("ACPC");
    case "CPAP_PS": return VM("CPAP/PS");
    case "TUBO_T": return O2("Tubo T");
    case "CNAF_TQT": return O2("CTAF");
    case "VALVULA_FONACION": return flujoO2 ? O2("Válvula de fonación") : { va, soporte: "Ambiente", modo: "Válvula de fonación" };
    case "O2_NARICERA": return O2("NRC");
    case "O2_VENTURI": return O2("MMV");
    case "O2_RESERVORIO": return O2("MR");
    // El RCE no tiene mascarilla simple: queda con el nombre viejo, que el RCE sigue leyendo.
    case "O2_MASCARILLA": return O2("Mascarilla");
    case "CNAF": return O2("CNAF");
    // VNI con vía natural: Kaptus no pregunta la interfaz; el RCE la pide (Full Face u Oronasal).
    case "VNI_CPAP": return via === "TQT" ? VM("CPAP") : { va: "Full Face", soporte: "VNI", modo: "CPAP" };
    case "VNI_ST": return via === "TQT" ? VM("S/T") : { va: "Full Face", soporte: "VNI", modo: "S/T" };
    case "AVAPS": return via === "TQT" ? VM("AVAPS") : { va: "Full Face", soporte: "VNI", modo: "AVAPS" };
    case "AIRE_AMBIENTE": return { va, soporte: "Ambiente", modo: "Sin soporte" };
  }
}

/** Nombre de cada sedante en los botones del RCE (lorazepam no está allá: no se manda). */
const SEDANTE_RCE: Readonly<Record<string, string>> = { fentanilo: "Fentanyl", propofol: "Propofol", midazolam: "Midazolam", dexmedetomidina: "Precedex" };

/** «Noradrenalina 0,12 mcg/kg/min» (escalón si lo tiene). */
const bomba = (x: { nombre: string; dosis: number; unidad: string; escalon: number | null }): string =>
  `${x.nombre} ${String(x.dosis).replace(".", ",")} ${x.unidad}${x.escalon !== null ? ` (esc. ${x.escalon})` : ""}`;

/** Solo lo que tiene dato (el RCE descarta el resto). */
function limpio(o: Record<string, string | number | boolean | null | undefined>): Record<string, string | number | boolean> {
  const out: Record<string, string | number | boolean> = {};
  for (const [k, v] of Object.entries(o)) if (v !== null && v !== undefined && v !== "") out[k] = v;
  return out;
}

/** Un control de Kaptus en el idioma del RCE. Null si la cama no tiene número. */
export function controlParaRce(c: Control, ep: Episodio, eventos: readonly EventoClinico[] = []): ItemParaRce | null {
  const cama = camaRce(ep.cama);
  if (cama === null) return null;
  const v = c.ventilacion;
  const d = calcularDerivados(c, calcularPbw(ep.tallaCm, ep.sexo));
  const s = soporteRce(c.viaAerea, v.modalidad, v.flujo);
  const vni = s.soporte === "VNI" || ((v.modalidad === "VNI_ST" || v.modalidad === "AVAPS" || v.modalidad === "VNI_CPAP") && c.viaAerea === "TQT");
  const o2 = s.soporte !== "VM" && s.soporte !== "VNI";
  // 6-dic-2026 (Manuel: «CTAF, el flujo no se carga», cama 17): el alto flujo (CNAF y CTAF) lleva su
  // flujo en VENT_FLUJO, el campo «Flujo L/m» del RCE; VENT_LITROS es de naricera, MR, tubo T y válvula.
  const altoFlujo = v.modalidad === "CNAF" || v.modalidad === "CNAF_TQT";
  const g = c.glasgow ? calcularGlasgow(c.glasgow, c.viaAerea) : null;
  const dva = [...infusionesActivas(c.infusiones, "DVA"), ...infusionesActivas(c.infusiones, "INOTROPO")];
  // Sedación (25-nov-2026, Diego: «que pase fármacos y escalón»): los sedantes en curso con los
  // nombres del RCE y el escalón más alto; sin escalón (dosis libre) es «Fuera de escalón».
  // Sin sedantes en el control es «Sin sedación»: el control siempre declara las infusiones.
  const sed = infusionesActivas(c.infusiones, "SEDANTE");
  const otras = [...infusionesActivas(c.infusiones, "ANTIARRITMICO"), ...infusionesActivas(c.infusiones, "VASODILATADOR"), ...infusionesActivas(c.infusiones, "BNM")];
  const sedTipo = !sed.length ? "Sin sedación" : sed.some((x) => x.escalon === null) ? "Fuera de escalón" : `Escalón ${Math.max(...sed.map((x) => x.escalon ?? 0))}`;
  const sedFarmacos = sed.map((x) => SEDANTE_RCE[x.id]).filter((x): x is string => !!x);
  const aspecto = c.kineResp.aspecto ? ASPECTOS_SECRECIONES.find((a) => a.val === c.kineResp.aspecto)?.label ?? "" : "";
  const datos = limpio({
    VENT_VIA_AEREA: s.va, VENT_SOPORTE: s.soporte, VENT_MODO: s.modo,
    // Vt: el programado en ACVC; en el resto, el espirado (como lo lee la hoja del RCE).
    VENT_VT: v.modalidad === "ACVC" ? v.vtProgramado : v.vtEspirado,
    VENT_FLUJO: o2 && !altoFlujo ? null : v.flujo, VENT_TI: v.ti,
    VENT_FR: v.frTotal ?? v.frProgramada,
    VENT_PEEP: vni ? null : v.peep, VENT_EPAP: vni ? v.peep : null,
    VENT_PS: !vni && v.modalidad === "CPAP_PS" ? v.presion : null, VENT_IPAP: vni && v.modalidad !== "VNI_CPAP" ? v.presion : null,
    VENT_PMAX: v.pPico, VENT_PMEDIA: v.pMedia, VENT_PPL: v.pPlateau, VENT_AUTOPEEP: v.autoPeep,
    VENT_FIO2: v.fio2, VENT_SPO2: c.spo2, VENT_LITROS: o2 && !altoFlujo ? v.flujo : null, VENT_TEMP: v.temperatura,
    CALC_ML_KG: d.mlKgGuia, CALC_DP: d.drivingPressure, CALC_CESR: d.compliance, CALC_IE: d.relacionIE, CALC_TOBIN: d.tobin, CALC_VOL_MIN: d.volumenMinuto,
    SED_GCS_TOT: g ? g.display : null, SED_GCS_O: c.glasgow?.ocular, SED_GCS_V: g ? (g.intubado ? "T" : c.glasgow?.verbal) : null, SED_GCS_M: c.glasgow?.motora,
    SED_SAS: c.sas, SED_TIPO: sedTipo, SED_FARMACOS: sedFarmacos.length ? sedFarmacos.join(", ") : null,
    HEMO_DVA: dva.length ? "Sí" : null, HEMO_NUM_DVA: dva.length || null,
    // 25-nov-2026 (Diego): las bombas con su dosis, para verlas en el RCE en vez de «múltiples drogas».
    KAP_DVA_DETALLE: dva.length ? dva.map(bomba).join(" · ").slice(0, 200) : null,
    KAP_DVA_NIVEL: dva.length ? semaforoDva(c.infusiones) : null,
    KAP_SED_DETALLE: sed.length ? sed.map(bomba).join(" · ").slice(0, 200) : null,
    // 9-dic-2026 (Diego: «amiodarona, nitroglicerina, todo con su dosis»): el resto de las bombas en curso
    // (antiarrítmicos, vasodilatadores y BNM), para la sábana y el texto del RCE.
    KAP_OTRAS_DETALLE: otras.length ? otras.map(bomba).join(" · ").slice(0, 200) : null,
    // 30-nov-2026 (Diego): sin sedantes, el RCE muestra el estado de conciencia (vigil, somnoliento…) en vez del SAS.
    // 30-nov-2026 (Diego: «TOT N° y cm desde el celular; se pueden corregir en el PC»): el tubo y la cánula vigentes.
    KAP_TOT_N: ep.viaAereaActual === "TET" ? ep.calibreVia : null, KAP_TOT_CM: ep.viaAereaActual === "TET" ? ep.fijacionCm : null,
    KAP_TQT_N: ep.viaAereaActual === "TQT" ? ep.calibreVia : null, KAP_TQT_TIPO: ep.viaAereaActual === "TQT" ? ep.tipoCanula ?? null : null,
    KAP_VIGILIA: c.vigilia ? (ESTADOS_VIGILIA.find((x) => x.val === c.vigilia)?.label ?? null) : null,
    KAP_FC: c.fc, KAP_PAS: c.pas, KAP_PAD: c.pad, KAP_PAM: d.pam,
    RESP_SECR_CAR: aspecto || null, RESP_SECR_REOL: c.kineResp.reologia?.toLowerCase() ?? null, RESP_SECR_QTY: c.kineResp.cantidad === "TOSE_DEGLUTE" ? "auto" : c.kineResp.cantidad?.toLowerCase() ?? null,
    // 28-nov-2026 (Diego: «que los datos que guardo sean los que realmente viajan»): lo que el celular
    // anotaba y no llegaba al RCE. Neuromonitoreo, manejo de secreciones, asincronía, IPAP máx. y la nota.
    KAP_PIC: c.neuro?.pic ?? null, KAP_ETCO2: c.neuro?.etco2 ?? null,
    KAP_DVE: c.neuro?.dveAbierta === null || c.neuro?.dveAbierta === undefined ? null : (c.neuro.dveAbierta ? "abierta" : "cerrada"),
    KAP_DVE_ALT: c.neuro?.dveAlturaCmH2O ?? null,
    KAP_TOS: c.kineResp.tos ? c.kineResp.tos.toLowerCase() : null, KAP_PFT: c.kineResp.flujoPicoTos ?? null,
    KAP_DEGLUCION: c.kineResp.deglucion ? c.kineResp.deglucion.toLowerCase() : null,
    // 30-nov-2026 (Diego): válvula de fonación con TQT: presión ocluida (corte 12 cmH₂O) y test de azul.
    KAP_POCL: c.ventilacion.pOclusion ?? null, KAP_TEST_AZUL: c.kineResp.testAzul ? c.kineResp.testAzul.toLowerCase() : null,
    KAP_ASINCRONICO: s.soporte === "VM" ? v.asincronico === true : null,
    VENT_IPAP_MAX: vni ? v.presionMax ?? null : null,
    KAP_OBS: c.observaciones && c.observaciones.trim() ? c.observaciones.trim().slice(0, 300) : null
  });
  const ev = c.eventoId ? eventos.find((e) => e.id === c.eventoId) : undefined;
  const cod = ev ? eventoRceDe(ev, eventos) : null;
  return {
    id: c.id, tipo: "CONTROL", cama, horaToma: horaLocal(c.registradoEn), autor: c.rutAutor, datos, equipos: equiposRce(ep.equipos),
    ...(cod ? { eventos: [{ tipo: cod, hora: ev!.hora }] } : {})
  };
}

/**
 * El código del RCE para un evento de Kaptus (primera tanda del PRD); null = no se envía.
 * `eventos` (los del episodio): con ellos, la PRIMERA intubación viaja como «INTUBACION» y no como
 * «REINTUBACION» (10-dic-2026: el RCE la contaba como reintubación). Sin ellos, como siempre.
 */
export function eventoRceDe(e: EventoClinico, eventos?: readonly EventoClinico[]): string | null {
  switch (e.tipo) {
    case "EXTUBACION_PROGRAMADA": return "EXTUBACION";
    case "AUTOEXTUBACION": return e.accidental ? "EXTUBACION_ACCIDENTAL" : "AUTOEXTUBACION";
    case "REINTUBACION": return eventos && !esReintubacion(e, eventos) ? "INTUBACION" : "REINTUBACION";
    case "FALLA_POST_EXTUB": return "FALLA_POST_EXTUB";
    case "DECANULACION": return "DECANULACION";
    case "DESVINCULACION": return "DESVINCULACION";
    case "RECONEXION": return "RECONEXION";
    case "CAMBIO_TUBO": return "CAMBIO_TUBO";
    case "CAMBIO_CANULA": return "CAMBIO_CANULA";
    case "AJUSTE_TUBO": return "AJUSTE_TUBO";
    case "INICIO_PVE": return "PVE";
    case "FIN_PVE": return "PVE_FIN";
    case "PVE_NO_REALIZADA": return "PVE_NO_REALIZADA";
    case "PVE_SIN_EXTUBAR": return "PVE_SIN_EXTUBAR";
    case "TRAQUEOSTOMIA": return "TQT";
    case "INICIO_PRONO": return "PRONO";
    case "SUPINACION": return "SUPINO";
    case "TERAPIA_FISICA": return "KTM";
    case "IMT": return "IMT";
    case "EDUCACION": return "EDUCACION";
    case "AET": return "AET";
    case "METAS": return "METAS";
    case "SUPERVISION_SUCCION": return "SUPERVISION_SUCCION";
    case "TOMA_CULTIVO": return "CULTIVO";
    case "TRASLADO_IMAGEN": return "IMAGEN";
    case "ASISTENCIA_PROCEDIMIENTO":
    case "ASISTENCIA_FBC": return "ASISTENCIA";
    case "EVALUACION_PUNTUAL": return "EVALUACION";
    // Automáticos al guardar el control (23-nov-2026): sedantes o BNM que se apagan.
    case "SUSPENSION_SEDACION": return "SUSPENSION_SEDACION";
    case "SUSPENSION_DVA": return "SUSPENSION_DVA";
    case "FIN_BNM": return "FIN_BNM";
    // Evento escrito a mano (22-nov-2026): llega al RCE como nota con su texto y su hora.
    case "EVENTO_LIBRE": return "NOTA";
    // Coordinación anula un evento (25-nov-2026): el RCE lo marca anulado en su copia y deja de contarlo.
    case "ANULACION_EVENTO": return e.origen === "RCE" ? null : "ANULACION";
    // Corrección de hora (26-nov-2026). La que vino del RCE no se le devuelve.
    case "CORRECCION_EVENTO": return e.origen === "RCE" ? null : "CORRECCION";
    // Lo editado en el PC (8-dic-2026): vino del RCE, no se le devuelve.
    case "AJUSTE_RCE": return null;
    // Lo que anota quien recibe la entrega: es del celular, no va al RCE.
    case "NOTA_ENTREGA": return "NOTA_ENTREGA";
    // Cambio de cama (23-nov-2026): el RCE mueve al paciente igual que «mover a cama vacía».
    case "TRASLADO_CAMA": return "TRASLADO";
    // Cambio de ventilador u otro equipo de la sala (23-nov-2026): el RCE lo pone en la cama.
    case "CAMBIO_EQUIPOS": return "EQUIPOS";
    // Ronda de equipos (23-nov-2026): el RCE la marca como revisada (check de la cama en el turno).
    case "RONDA_EQUIPOS": return "RONDA";
    // Cambio de filtro: el RCE escribe la fecha de etiqueta en la cama (manda la última edición).
    // La fecha que vino del RCE (28-nov-2026) no se le devuelve.
    case "CAMBIO_HMEF":
    case "CAMBIO_FILTRO": return e.origen === "RCE" ? null : "FILTRO";
    default: return null;
  }
}

/** Un evento de Kaptus en el idioma del RCE. Null si no está en la primera tanda o la cama no tiene número. */
export function eventoParaRce(e: EventoClinico, ep: Episodio, eventos?: readonly EventoClinico[]): ItemParaRce | null {
  const cama = camaRce(ep.cama);
  const evento = eventoRceDe(e, eventos);
  if (cama === null || evento === null) return null;
  const real = "realizadaEn" in e && typeof e.realizadaEn === "string" ? e.realizadaEn : e.registradoEn;
  const x = e as unknown as Record<string, unknown>;
  const simple = (k: string): string | number | boolean | null => {
    const val = x[k];
    return typeof val === "string" || typeof val === "number" || typeof val === "boolean" ? val : null;
  };
  const datos: Record<string, string | number | boolean> = limpio({
    hora: e.hora, dispositivo: simple("dispositivo"), sinPve: simple("sinPve"), accidental: simple("accidental"),
    exitosa: simple("exitosa"), realizada: simple("realizada"), nivel: simple("nivel"), muestra: simple("muestra"),
    destino: simple("destino"), escala: simple("escala"), total: simple("total"), razon: simple("razon"), motivo: simple("motivo"),
    desde: simple("desde"), hasta: simple("hasta"), descripcion: e.tipo === "NOTA_ENTREGA" ? e.texto.slice(0, 140) : simple("descripcion"),
    // Prellenado de la evolución del RCE (24-nov-2026): el detalle que pide cada bloque del formulario.
    duracionMin: simple("duracionMin"), via: simple("via"), calibre: simple("calibre"), fijacionCm: simple("fijacionCm"),
    dirigidaA: simple("dirigidaA"), ems: simple("ems"), procedimiento: simple("procedimiento"),
    grupo: simple("grupo"), estado: simple("estado"), borg: simple("borg"), minutos: simple("minutos"), asistencia: simple("asistencia"), ims: simple("ims")
  });
  // La misma frase que se lee en el celular (28-nov-2026, «unificar»): el RCE la muestra tal cual en la sábana
  // y en la evolución, así un evento se llama igual en los dos lados. Sin RUT ni nombres (el RCE lo revisa).
  const texto = describirEvento(e).slice(0, 140);
  if (texto && !/\b\d{1,2}\.?\d{3}\.?\d{3}-?[\dkK]\b/.test(texto)) datos["texto"] = texto;
  if (e.tipo === "ANULACION_EVENTO") Object.assign(datos, { anula: e.anulaId, motivo: e.motivo.slice(0, 200) });
  if (e.tipo === "CORRECCION_EVENTO") Object.assign(datos, { corrige: e.corrigeId, en: horaLocal(e.en), motivo: e.motivo.slice(0, 200) });
  // 30-nov-2026: la gasometría lleva sus valores (el RCE los pone en sus casillas de GSA y la PaFi).
  if (e.tipo === "EVALUACION_PUNTUAL" && e.escala === "GSA") for (const [k, val] of Object.entries(e.valores)) if (typeof val === "number") datos[`gsa_${k}`] = val;
  if (e.tipo === "METAS") Object.assign(datos, metasADatos(e.metas));
  if (e.tipo === "SUPERVISION_SUCCION") Object.assign(datos, { supervisado: e.supervisado.slice(0, 8), resp: respuestasATexto(e.respuestas), cumple: e.cumple });
  // 1-dic-2026 (Diego: «se reintubó y en el RCE seguía con CNAF»): los eventos de vía aérea dicen con qué QUEDA el
  // paciente, en los términos del RCE; el RCE cambia la cama al tiro (la cifra oficial sigue en la evolución).
  const queda = quedaConRce(e);
  if (queda) Object.assign(datos, queda);
  if (e.tipo === "SUSPENSION_SEDACION" || e.tipo === "SUSPENSION_DVA") Object.assign(datos, { farmacos: e.farmacos.join(", ").slice(0, 200) });
  if (e.tipo === "RONDA_EQUIPOS") Object.assign(datos, { hallazgos: e.hallazgos.map((h) => h.texto).join("; ").slice(0, 300) });
  if (e.tipo === "CAMBIO_HMEF" || e.tipo === "CAMBIO_FILTRO") {
    const k = e.tipo === "CAMBIO_HMEF" ? "hme" : e.elemento === "TRACHCARE" ? "tc" : "hepa";
    const fecha = e.fechaEtiqueta && /^\d{4}-\d{2}-\d{2}$/.test(e.fechaEtiqueta) ? e.fechaEtiqueta : horaLocal(e.registradoEn).slice(0, 10);
    Object.assign(datos, { k, fecha });
  }
  const equipos = e.tipo === "CAMBIO_EQUIPOS" ? { equipos: equiposRce(e.equipos) } : e.tipo === "TRASLADO_CAMA" ? { equipos: equiposRce(ep.equipos) } : {};
  return { id: e.id, tipo: "EVENTO", cama, horaToma: horaLocal(real), autor: e.rutAutor, evento, datos, ...equipos };
}

/**
 * La pauta de cotejo APK en el idioma del RCE (28-nov-2026, Diego: «el APK en ambos»). Viaja como un
 * evento más («APK»): el RCE la guarda con los eventos del teléfono, la nombra en la sábana y la
 * imprime en su hoja APK con las marcas ya puestas. Las marcas van en el orden del papel, separadas
 * por coma («1,1,0,NA,…»). La observación viaja como descripción (el RCE la corta a 140).
 */
export function apkParaRce(a: ValidacionApk, ep: Episodio): ItemParaRce | null {
  const cama = camaRce(ep.cama);
  if (cama === null) return null;
  const fechaHora = /^\d{4}-\d{2}-\d{2}$/.test(a.fecha) && /^\d{2}:\d{2}$/.test(a.hora) ? `${a.fecha} ${a.hora}` : horaLocal(a.registradoEn);
  const datos = limpio({
    hora: a.hora, fecha: a.fecha, resultado: a.resultado, marcas: a.marcas.join(","),
    siglas: a.siglas.slice(0, 8), version: a.versionPauta.slice(0, 40), descripcion: a.observacion ? a.observacion.slice(0, 140) : null
  });
  return { id: a.id, tipo: "EVENTO", cama, horaToma: fechaHora, autor: a.rutAutor, evento: "APK", datos };
}

/** Vía aérea, soporte y modo con que queda el paciente tras un evento de vía aérea (null si no cambia la vía). */
export function quedaConRce(e: EventoClinico): { vaFin: string; sopFin: string; modoFin: string } | null {
  switch (e.tipo) {
    case "REINTUBACION": return { vaFin: e.via === "TQT" ? "TQT" : "TOT", sopFin: "VM", modoFin: "" };
    case "TRAQUEOSTOMIA": return { vaFin: "TQT", sopFin: "", modoFin: "" };
    case "EXTUBACION_PROGRAMADA":
    case "AUTOEXTUBACION":
    case "DECANULACION": {
      const m = MODALIDAD_POR_DISPOSITIVO[e.dispositivo];
      if (!m) return null;   // reintubación inmediata: la vía la fija el evento que sigue
      const r = soporteRce("NATURAL", m, null);
      return { vaFin: r.va, sopFin: r.soporte, modoFin: r.modo };
    }
    default: return null;
  }
}

/** El RCE ya dio el alta y el celular solo la reflejó: ese egreso no se devuelve al RCE. */
export const ALTA_DESDE_RCE = "Alta registrada en el RCE";
/** 6-dic-2026: episodio repetido del mismo paciente que el celular cerró solo. No es un egreso: ni va al RCE ni cuenta. */
export const DUPLICADO_CERRADO = "Episodio repetido (se cerró solo)";

/**
 * El egreso dado en el celular, en el idioma del RCE (2-dic-2026, Diego: «que cualquier colega dé el alta desde el
 * celular, pero que el RCE archive igual la información»). El RCE da el alta oficial de ESE episodio (archiva, libera
 * la cama y borra lo del paciente). Null si el episodio sigue activo, no tiene cama o el alta vino del RCE.
 */
export function egresoParaRce(ep: Episodio): ItemParaRce | null {
  const cama = camaRce(ep.cama);
  if (cama === null || ep.activo || !ep.egreso || ep.egreso.destino === ALTA_DESDE_RCE || ep.egreso.destino === DUPLICADO_CERRADO) return null;
  return { id: `alta-${ep.id}`.replace(/[^A-Za-z0-9_-]/g, "").slice(0, 64), tipo: "EVENTO", cama, horaToma: horaLocal(ep.egreso.en), autor: "", evento: "EGRESO",
    datos: limpio({ motivo: ep.egreso.motivo, destino: ep.egreso.destino ?? "" }) };
}
