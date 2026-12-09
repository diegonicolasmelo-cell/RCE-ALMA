/**
 * Evaluaciones puntuales: escalas funcionales, de fuerza, de destete y de imagen. No son
 * parte del control de rutina: se hacen aparte, con su hora REAL, y se registran como un
 * evento EVALUACION_PUNTUAL con sus valores y su total.
 *
 * Las escalas y sus pesos son los del RCE de la unidad (MRC-ss, FSS-ICU, CPAx, IMS,
 * prension, Pimax, fragilidad, Barthel, Charlson, tos y deglucion, ecografia). VISAGE y el
 * score de cuidados de via aerea no estan en el RCE: se arman de la literatura (Asehnoune
 * 2017; Coplin 2000). Nada se sugiere desde una evolucion anterior: el evaluador anota lo
 * que mide en el momento.
 *
 * Fragilidad, Barthel y Charlson son el estado PREVIO a la UCI: un dato unico del episodio.
 * Registrar otra vez es corregir (la ultima manda).
 */

import type { IdEscala, Sexo, ViaAerea } from "./tipos";

/** Las cuatro pestanas de Evaluaciones: cada bloque cabe en la pantalla, sin scroll. */
export type PestanaEval = "PREVIA" | "CONCIENCIA" | "FUERZA" | "PVE" | "GASES" | "IMAGEN" | "MEDICA";
export const PESTANAS_EVAL: readonly { readonly id: PestanaEval; readonly nombre: string }[] = [
  { id: "PREVIA", nombre: "Previa a la UCI" },
  { id: "CONCIENCIA", nombre: "Conciencia" },
  { id: "FUERZA", nombre: "Fuerza y función" },
  { id: "PVE", nombre: "PVE y extubación" },
  { id: "GASES", nombre: "Gases" },
  { id: "IMAGEN", nombre: "Imagen" },
  /** 6-dic-2026: gravedad y comorbilidad. Solo el perfil médico las completa (ver ESCALAS_SOLO_MEDICO). */
  { id: "MEDICA", nombre: "Gravedad y comorbilidad" }
];

/**
 * Escalas que SOLO completa el perfil médico (6-dic-2026, pedido de Diego). Los demás perfiles clínicos las consultan.
 * El candado vive también en el servidor (svc_movil / Codigo.gs).
 */
export const ESCALAS_SOLO_MEDICO: readonly IdEscala[] = ["APACHE_II", "SOFA", "CHARLSON"];
export const esEscalaSoloMedico = (id: IdEscala | string): boolean => (ESCALAS_SOLO_MEDICO as readonly string[]).includes(String(id));
/** Las pestañas que ve cada perfil al registrar: el médico solo la suya; la kinesiología, todas menos esa. */
export function pestanasDePerfil(medico: boolean): readonly { readonly id: PestanaEval; readonly nombre: string }[] {
  return PESTANAS_EVAL.filter((p) => (medico ? p.id === "MEDICA" : p.id !== "MEDICA"));
}

export interface OpcionCampo {
  /** Lo que se guarda. En `chk`, el peso de la opcion (Charlson) o 1. */
  readonly val: number;
  readonly label: string;
  readonly desc?: string;
}

/**
 * num: un numero escrito. ops: una opcion por fila (botones). lista: una opcion de una lista
 * vertical (fragilidad, IMS). chk: varias opciones marcables (Charlson, hallazgos).
 */
export type TipoCampo = "num" | "ops" | "lista" | "chk";

export interface CampoEscala {
  readonly id: string;
  readonly etiqueta: string;
  readonly tipo: TipoCampo;
  readonly min?: number;
  readonly max?: number;
  readonly unidad?: string;
  readonly opciones?: readonly OpcionCampo[];
  /** Solo se pide con esta via aerea (p. ej. el azul de metileno con TQT). */
  readonly soloVia?: ViaAerea;
}

export interface DefEscala {
  readonly id: IdEscala;
  readonly nombre: string;
  readonly corto: string;
  readonly pestana: PestanaEval;
  readonly campos: readonly CampoEscala[];
  /** Dato unico del episodio (estado previo a la UCI): registrar otra vez lo corrige. */
  readonly unico?: boolean;
  /** Escala de una version anterior: se sigue leyendo, pero ya no se ofrece. */
  readonly oculta?: boolean;
}

/** "No evaluable" en las escalas que lo admiten (MRC-ss, FSS-ICU). */
export const NE = -1;

const rango = (desde: number, hasta: number): OpcionCampo[] => Array.from({ length: hasta - desde + 1 }, (_, i) => ({ val: desde + i, label: String(desde + i) }));
const SINO: readonly OpcionCampo[] = [{ val: 1, label: "Sí" }, { val: 0, label: "No" }];

// --- Escala clinica de fragilidad (lamina de la unidad, como en el RCE) ---
export const ECF_NIVELES: readonly { readonly nivel: number; readonly fondo: string; readonly tinta: string; readonly nombre: string; readonly desc: string }[] = [
  { nivel: 1, fondo: "#15803d", tinta: "#fff", nombre: "Muy en forma", desc: "Robustas, activas, enérgicas y motivadas. Ejercicio regular; entre las más en forma para su edad." },
  { nivel: 2, fondo: "#22c55e", tinta: "#fff", nombre: "En forma", desc: "Sin síntomas de enfermedad activa, menos en forma que 1. Ejercicio ocasional (p. ej. estacional)." },
  { nivel: 3, fondo: "#84cc16", tinta: "#1a2e05", nombre: "Se las arregla bien", desc: "Problemas médicos bien controlados; no activas más allá de la rutina de caminar." },
  { nivel: 4, fondo: "#eab308", tinta: "#422006", nombre: "Vive con fragilidad muy leve", desc: "Antes «vulnerable»: no depende de otros, pero los síntomas limitan actividades. Queja común: estar lento o cansado." },
  { nivel: 5, fondo: "#f59e0b", tinta: "#422006", nombre: "Vive con fragilidad leve", desc: "Enlentecimiento evidente; ayuda en AIVD (finanzas, transporte, tareas domésticas pesadas, medicamentos)." },
  { nivel: 6, fondo: "#f97316", tinta: "#fff", nombre: "Vive con fragilidad moderada", desc: "Ayuda en todas las actividades del exterior y mantención de la casa; problemas con escaleras, ayuda para bañarse." },
  { nivel: 7, fondo: "#ef4444", tinta: "#fff", nombre: "Vive con fragilidad severa", desc: "Totalmente dependiente para el cuidado personal (causa física o cognitiva); estable, sin alto riesgo de morir (~6 meses)." },
  { nivel: 8, fondo: "#b91c1c", tinta: "#fff", nombre: "Vive con fragilidad muy severa", desc: "Totalmente dependiente y próximo al final de la vida; no suele recuperarse ni de una enfermedad menor." },
  { nivel: 9, fondo: "#7f1d1d", tinta: "#fff", nombre: "Enfermedad terminal", desc: "Esperanza de vida menor a 6 meses sin fragilidad severa evidente." }
];

const BARTHEL: readonly (readonly [string, readonly (readonly [number, string])[]])[] = [
  ["Comer", [[0, "Incapaz"], [5, "Necesita ayuda (cortar, untar…)"], [10, "Independiente"]]],
  ["Lavarse (baño/ducha)", [[0, "Dependiente"], [5, "Independiente"]]],
  ["Vestirse", [[0, "Dependiente"], [5, "Necesita ayuda"], [10, "Independiente"]]],
  ["Arreglarse (aseo personal)", [[0, "Dependiente"], [5, "Independiente"]]],
  ["Deposición", [[0, "Incontinente"], [5, "Accidente ocasional"], [10, "Continente"]]],
  ["Micción", [[0, "Incontinente o sonda"], [5, "Accidente ocasional"], [10, "Continente"]]],
  ["Uso del retrete", [[0, "Dependiente"], [5, "Necesita ayuda"], [10, "Independiente"]]],
  ["Traslado sillón-cama", [[0, "Incapaz"], [5, "Gran ayuda (1-2 personas)"], [10, "Mínima ayuda o supervisión"], [15, "Independiente"]]],
  ["Deambulación", [[0, "Inmóvil"], [5, "Independiente en silla de ruedas"], [10, "Camina con ayuda de 1 persona"], [15, "Independiente (puede usar bastón)"]]],
  ["Escaleras", [[0, "Incapaz"], [5, "Necesita ayuda o supervisión"], [10, "Independiente"]]]
];

export const CHARLSON: readonly OpcionCampo[] = [
  [1, "Infarto agudo al miocardio"], [1, "Insuficiencia cardíaca congestiva"], [1, "Enfermedad vascular periférica"], [1, "ACV o TIA"], [1, "Demencia"],
  [1, "EPOC / enfermedad pulmonar crónica"], [1, "Enfermedad del tejido conectivo"], [1, "Úlcera péptica"], [1, "Hepatopatía leve"], [1, "Diabetes sin daño de órgano"],
  [2, "Hemiplejía"], [2, "ERC moderada-severa"], [2, "Diabetes con daño de órgano"], [2, "Tumor sólido sin metástasis"], [2, "Leucemia"], [2, "Linfoma"],
  [3, "Hepatopatía moderada-severa"], [6, "Tumor sólido metastásico"], [6, "VIH/SIDA"]
].map(([val, label]) => ({ val: val as number, label: label as string }));

const MRC_MOV = ["Abducción de hombro", "Flexión de codo", "Extensión de muñeca", "Flexión de cadera", "Extensión de rodilla", "Dorsiflexión de tobillo"];

const FSS_COMUN = ["Incapaz de intentar o completar por debilidad", "Dependiente: se realiza, no asiste en absoluto", "Asistencia máxima: realiza ≤25%", "Asistencia moderada: realiza 26-74%", "Asistencia mínima: realiza ≥75%", "Supervisión: indicaciones, sin asistencia física"];
const FSS: readonly (readonly [string, readonly string[]])[] = [
  ["Girar en cama", [...FSS_COMUN, "Independiente modificado: usa baranda o dispositivo", "Independiente: sin asistencia ni dispositivos"]],
  ["Supino → sedente", [...FSS_COMUN, "Independiente modificado: usa baranda o dispositivo", "Independiente: sin asistencia ni dispositivos"]],
  ["Sedente borde cama", [...FSS_COMUN, "Independiente modificado: usa manos o baranda", "Independiente: manos libres, sin apoyarse"]],
  ["Sedente → bípedo", [...FSS_COMUN, "Independiente modificado: usa apoyabrazos o baranda", "Independiente: sin empujarse de nada"]],
  ["Marcha", ["Incapaz de intentar o completar por debilidad", "Menos de 15 m con 1 persona, o cualquier distancia con 2", "≥15 m con asistencia de 1 persona", "≥45 m, realiza 50-74%", "≥45 m, realiza ≥75% (asistencia mínima o contacto manual)", "≥45 m con supervisión, sin asistencia física", "≥45 m con bastón, andador, órtesis o prótesis", "≥45 m sin asistencia ni dispositivos"]]
];

const CPAX: readonly (readonly [string, readonly string[]])[] = [
  ["Función respiratoria", ["Ventilación mandatoria completa", "VM mandatoria con esfuerzos espontáneos ocasionales", "VM con soporte del esfuerzo espontáneo (p. ej. PSV)", "Espontánea con CPAP/VNI", "Espontánea con O₂ suplementario", "Espontánea sin O₂"]],
  ["Tos", ["Ausente", "Débil e inefectiva, solo con succión profunda", "Débil, requiere asistencia/succión oral", "Débil pero productiva, sin asistencia", "Efectiva con estímulo o enseñanza", "Efectiva e independiente"]],
  ["Movilidad en cama (girar)", ["Incapaz / dependencia total", "Asistencia de ≥3 personas", "Asistencia de 2 personas", "Asistencia de 1 persona", "Supervisión o ayudas menores", "Independiente"]],
  ["Supino → sedente", ["Incapaz / dependencia total", "Asistencia de ≥3 personas", "Asistencia de 2 personas", "Asistencia de 1 persona", "Supervisión o ayudas menores", "Independiente"]],
  ["Equilibrio sedente (dinámico)", ["Incapaz de mantener sedente", "Mantiene con asistencia máxima", "Mantiene con asistencia moderada", "Mantiene con asistencia mínima", "Sin asistencia, sin alcanzar fuera de base", "Alcanza fuera de la base de sustentación sin apoyo"]],
  ["Equilibrio bípedo", ["Incapaz de ponerse de pie", "Bípedo con grúa/bipedestador", "Con andador alto + asistencia", "Con ayuda técnica menor o 1 asistente", "Sin ayudas, con supervisión", "Independiente sin ayudas"]],
  ["Sedente → bípedo", ["Incapaz", "Asistencia máxima (≥2 personas)", "Asistencia moderada + apoyo de brazos", "Asistencia mínima, usando brazos", "Independiente con apoyo de brazos", "Independiente sin apoyo de brazos"]],
  ["Transferencia cama → sillón", ["Incapaz", "Con grúa o deslizamiento (≥2 personas)", "Asistencia de 2 personas", "Asistencia de 1 persona", "Supervisión o ayudas menores", "Independiente"]],
  ["Marcha en el lugar", ["Incapaz", "Con grúa de marcha o 2 asistentes", "Con andador + asistencia", "Con ayuda técnica o 1 asistente", "Supervisión o ayudas menores", "Independiente sin ayudas"]],
  ["Prensión (% del predicho)", ["Sin contracción visible", "<20% del predicho", "<40% del predicho", "<60% del predicho", "<80% del predicho", "≥80% del predicho (≈normal)"]]
];

const IMS: readonly string[] = [
  "Nada: acostado, movilización pasiva", "Ejercicios en cama (activos o activo-asistidos)", "Traslado pasivo a sillón (sin bipedestación)", "Sedente al borde de la cama",
  "Bipedestación (con o sin ayuda)", "Transferencia cama a sillón de pie", "Marcha en el lugar (al lado de la cama)", "Marcha con asistencia de 2 o más personas",
  "Marcha con asistencia de 1 persona", "Marcha independiente con ayuda técnica", "Marcha independiente sin ayuda técnica"
];

const ACS: readonly (readonly [string, readonly string[]])[] = [
  ["Tos espontánea", ["Vigorosa", "Moderada", "Débil", "Ausente"]],
  ["Reflejo nauseoso", ["Vigoroso", "Moderado", "Débil", "Ausente"]],
  ["Cantidad de secreciones", ["Ninguna", "1 pasada", "2 pasadas", "3 o más pasadas"]],
  ["Viscosidad", ["Acuosa", "Espumosa", "Espesa", "Muy espesa, adherente"]],
  ["Aspecto", ["Claras", "Café", "Amarillas u opacas", "Verdes"]],
  ["Frecuencia de aspiración", ["Cada más de 3 h", "Cada 3 h", "Cada 2 h", "Cada 1 h o menos"]]
];

/** Deglucion: las categorias del RCE. */
export const OPCIONES_DEGLUCION_EVAL: readonly OpcionCampo[] = [
  { val: 3, label: "Adecuada" },
  { val: 2, label: "Alterada leve" },
  { val: 1, label: "Alterada severa" },
  { val: 0, label: "No evaluable" }
];

export const HALLAZGOS_ECO: readonly string[] = ["Patrón A bilateral", "Patrón B bilateral", "Patrón B focal", "Consolidación", "Derrame pleural", "Deslizamiento pleural ausente"];
/** Se conserva por compatibilidad: hallazgos para escribir en la nota. */
export const SUGERENCIAS_ECOGRAFIA: readonly string[] = [...HALLAZGOS_ECO, "Disfunción diafragmática"];

/** Intensidades de entrenamiento de la musculatura inspiratoria, en % de la Pimax. */
export const INTENSIDADES_PIM: readonly number[] = [50, 60, 70, 80];

const num = (id: string, etiqueta: string, unidad: string, extra: Partial<CampoEscala> = {}): CampoEscala => ({ id, etiqueta, tipo: "num", unidad, min: 0, ...extra });

/** El orden dentro de cada pestana es el de la pantalla. */
export const ESCALAS: readonly DefEscala[] = [
  // --- Previa a la UCI: datos unicos del episodio ---
  { id: "FRAGILIDAD", nombre: "Escala clínica de fragilidad", corto: "Fragilidad", pestana: "PREVIA", unico: true,
    campos: [{ id: "nivel", etiqueta: "Nivel de fragilidad previo a la UCI", tipo: "lista", min: 1, max: 9, opciones: ECF_NIVELES.map((n) => ({ val: n.nivel, label: n.nombre, desc: n.desc })) }] },
  { id: "BARTHEL", nombre: "Barthel previo", corto: "Barthel", pestana: "PREVIA", unico: true,
    campos: BARTHEL.map(([l, ops], i) => ({ id: `b${i + 1}`, etiqueta: `${i + 1}. ${l}`, tipo: "ops" as const, opciones: ops.map(([v, t]) => ({ val: v, label: String(v), desc: t })) })) },
  { id: "CHARLSON", nombre: "Comorbilidad de Charlson", corto: "Charlson", pestana: "MEDICA", unico: true,
    campos: [{ id: "c", etiqueta: "Comorbilidades (tocar las que tiene)", tipo: "chk", opciones: CHARLSON }] },
  // --- Delirio (25-nov-2026): CAM-ICU como evaluación, no como casilla del turno ---
  // --- Gravedad (6-dic-2026, solo el perfil médico) ---
  // APACHE II (Knaus 1985): peores valores de las PRIMERAS 24 h en UCI. 12 variables fisiológicas + edad + salud crónica.
  { id: "APACHE_II", nombre: "APACHE II (primeras 24 h en UCI)", corto: "APACHE II", pestana: "MEDICA", unico: true,
    campos: [
      num("temp", "Temperatura (rectal o central)", "°C", { min: 25, max: 45 }), num("pam", "Presión arterial media", "mmHg", { min: 10, max: 250 }),
      num("fc", "Frecuencia cardíaca", "lpm", { min: 0, max: 300 }), num("fr", "Frecuencia respiratoria", "rpm", { min: 0, max: 80 }),
      num("fio2", "FiO₂", "%", { min: 21, max: 100 }), num("pao2", "PaO₂", "mmHg", { min: 10, max: 700 }), num("paco2", "PaCO₂", "mmHg", { min: 5, max: 200 }),
      num("ph", "pH arterial", "", { min: 6.5, max: 8 }), num("na", "Sodio", "mEq/L", { min: 90, max: 200 }), num("k", "Potasio", "mEq/L", { min: 1, max: 10 }),
      num("crea", "Creatinina", "mg/dL", { min: 0, max: 25 }), { id: "ira", etiqueta: "¿Insuficiencia renal aguda? (duplica los puntos de creatinina)", tipo: "ops", opciones: SINO },
      num("hto", "Hematocrito", "%", { min: 5, max: 80 }), num("leu", "Leucocitos", "x10³/µL", { min: 0, max: 200 }),
      num("gcs", "Glasgow (15 si sedado: el previo a la sedación)", "", { min: 3, max: 15 }), num("edad", "Edad", "años", { min: 15, max: 110 }),
      { id: "cronica", etiqueta: "Insuficiencia orgánica severa o inmunocompromiso previo", tipo: "ops", opciones: [
        { val: 0, label: "No" }, { val: 5, label: "Sí · no operado o cirugía de urgencia" }, { val: 2, label: "Sí · posoperatorio electivo" }] }
    ] },
  // SOFA (Vincent 1996): peor valor de las ÚLTIMAS 24 h, 6 sistemas de 0 a 4.
  { id: "SOFA", nombre: "SOFA (peores valores de las últimas 24 h)", corto: "SOFA", pestana: "MEDICA",
    campos: [
      num("pafi", "PaO₂/FiO₂", "mmHg", { min: 20, max: 700 }), { id: "sop", etiqueta: "¿Con soporte ventilatorio (VM o VNI)?", tipo: "ops", opciones: SINO },
      num("plaq", "Plaquetas", "x10³/µL", { min: 0, max: 2000 }), num("bili", "Bilirrubina", "mg/dL", { min: 0, max: 60 }),
      { id: "cv", etiqueta: "Cardiovascular (dosis en µg/kg/min, al menos 1 h)", tipo: "lista", min: 0, max: 4, opciones: [
        { val: 0, label: "PAM ≥ 70 mmHg, sin drogas" }, { val: 1, label: "PAM < 70 mmHg" },
        { val: 2, label: "Dopamina ≤ 5 o dobutamina (cualquier dosis)" }, { val: 3, label: "Dopamina > 5, o adrenalina ≤ 0,1, o noradrenalina ≤ 0,1" },
        { val: 4, label: "Dopamina > 15, o adrenalina > 0,1, o noradrenalina > 0,1" }] },
      num("gcs", "Glasgow (el previo a la sedación si está sedado)", "", { min: 3, max: 15 }),
      num("crea", "Creatinina", "mg/dL", { min: 0, max: 25 }), num("diu", "Diuresis de 24 h (opcional)", "mL/día", { min: 0, max: 15000 })
    ] },
  { id: "CAM_ICU", nombre: "Delirio · CAM-ICU", corto: "CAM-ICU", pestana: "CONCIENCIA",
    campos: [
      { id: "ne", etiqueta: "¿Se puede evaluar?", tipo: "ops", opciones: [{ val: 0, label: "Sí" }, { val: 1, label: "No evaluable", desc: "Sedación profunda o coma (SAS 1-2)" }] },
      { id: "r1", etiqueta: "1. Cambio agudo o curso fluctuante del estado mental", tipo: "ops", opciones: SINO },
      { id: "r2", etiqueta: "2. Inatención (más de 2 errores)", tipo: "ops", opciones: SINO },
      { id: "r3", etiqueta: "3. Nivel de conciencia alterado (SAS distinto de 4)", tipo: "ops", opciones: SINO },
      { id: "r4", etiqueta: "4. Pensamiento desorganizado", tipo: "ops", opciones: SINO }
    ] },
  // --- Cooperación (29-nov-2026): el S5Q vuelve al celular, como evaluación junto al CAM-ICU ---
  { id: "S5Q", nombre: "Cooperación · S5Q", corto: "S5Q", pestana: "CONCIENCIA",
    campos: [
      { id: "q1", etiqueta: "1. Abra y cierre los ojos", tipo: "ops", opciones: SINO },
      { id: "q2", etiqueta: "2. Míreme", tipo: "ops", opciones: SINO },
      { id: "q3", etiqueta: "3. Abra la boca y saque la lengua", tipo: "ops", opciones: SINO },
      { id: "q4", etiqueta: "4. Asienta con la cabeza", tipo: "ops", opciones: SINO },
      { id: "q5", etiqueta: "5. Levante las cejas cuando yo cuente hasta 5", tipo: "ops", opciones: SINO }
    ] },
  // --- Gasometría (30-nov-2026): se anota a mano; la PaFi se ANOTA (a veces solo hay PaFi), no se calcula ---
  { id: "GSA", nombre: "Gasometría arterial", corto: "GSA", pestana: "GASES",
    campos: [num("ph", "pH", "", { min: 6.5, max: 8 }), num("pao2", "PaO₂", "mmHg", { max: 700 }), num("paco2", "PaCO₂", "mmHg", { max: 200 }),
      num("hco3", "HCO₃⁻", "mEq/L", { max: 80 }), num("eb", "Exceso de base", "mEq/L", { min: -40, max: 40 }), num("lact", "Lactato", "mmol/L", { max: 40 }),
      num("sao2", "SaO₂", "%", { max: 100 }), num("fio2", "FiO₂ al momento", "%", { min: 21, max: 100 }), num("pafi", "PaFi", "", { max: 700 }),
      // 30-nov-2026 (Diego): del informe pegado o fotografiado vienen también Hb y K⁺ (opcionales).
      num("hb", "Hemoglobina", "g/dL", { max: 25 }), num("k", "Potasio (K⁺)", "mmol/L", { max: 10 }),
      num("pcr", "PCR", "mg/L", { max: 800 }), num("leuco", "Leucocitos", "x10³/µL", { max: 200 })] },
  // --- Fuerza y funcion ---
  { id: "MRC_SS", nombre: "Fuerza muscular MRC-ss", corto: "MRC-ss", pestana: "FUERZA",
    campos: MRC_MOV.flatMap((m, i) => [
      { id: `m${i + 1}d`, etiqueta: `${i + 1}. ${m} · der.`, tipo: "ops" as const, min: 0, max: 5, opciones: [...rango(0, 5), { val: NE, label: "NE", desc: "No evaluable" }] },
      { id: `m${i + 1}i`, etiqueta: `${i + 1}. ${m} · izq.`, tipo: "ops" as const, min: 0, max: 5, opciones: [...rango(0, 5), { val: NE, label: "NE", desc: "No evaluable" }] }
    ]) },
  { id: "FSS_ICU", nombre: "Estado funcional FSS-ICU", corto: "FSS-ICU", pestana: "FUERZA",
    campos: FSS.map(([l, d], i) => ({ id: `a${i + 1}`, etiqueta: `${i + 1}. ${l}`, tipo: "ops" as const, min: 0, max: 7,
      opciones: [...d.map((t, v) => ({ val: v, label: String(v), desc: t })), { val: NE, label: "NE", desc: "No evaluable por causa distinta a debilidad" }] })) },
  { id: "CPAX", nombre: "CPAx · Chelsea Critical Care", corto: "CPAx", pestana: "FUERZA",
    campos: CPAX.map(([l, d], i) => ({ id: `c${i + 1}`, etiqueta: `${i + 1}. ${l}`, tipo: "ops" as const, min: 0, max: 5, opciones: d.map((t, v) => ({ val: v, label: String(v), desc: t })) })) },
  { id: "IMS", nombre: "Movilidad en UCI (IMS)", corto: "IMS", pestana: "FUERZA",
    campos: [{ id: "nivel", etiqueta: "Lo máximo que logró hoy", tipo: "lista", min: 0, max: 10, opciones: IMS.map((t, v) => ({ val: v, label: t })) }] },
  { id: "DINAMOMETRIA", nombre: "Prensión manual (dinamometría)", corto: "Prensión", pestana: "FUERZA",
    campos: [num("kg", "Prensión · mejor intento", "kg", { max: 100 })] },
  { id: "FUERZA_RESPIRATORIA", nombre: "PIM y PEM · fuerza respiratoria", corto: "Pimáx", pestana: "FUERZA",
    campos: [num("pim", "Pimáx · valor absoluto", "cmH₂O", { min: -250, max: 250 }), num("pem", "PEM · opcional", "cmH₂O", { min: -250, max: 300 })] },
  // --- PVE y extubacion ---
  { id: "TOS_DEGLUCION", nombre: "Tos y deglución", corto: "Tos y deglución", pestana: "PVE",
    campos: [
      num("pcf", "Flujo pico de tos", "L/min", { max: 900 }),
      { id: "deg", etiqueta: "Deglución", tipo: "ops", opciones: OPCIONES_DEGLUCION_EVAL },
      { id: "bdt", etiqueta: "Test de azul de metileno (BDT)", tipo: "ops", opciones: [{ val: 1, label: "Positivo" }, { val: 0, label: "Negativo" }], soloVia: "TQT" },
      num("ptt", "P. transtraqueal con válvula de fonación", "cmH₂O", { max: 60, soloVia: "TQT" })
    ] },
  { id: "VISAGE", nombre: "VISAGE (neurocríticos)", corto: "VISAGE", pestana: "PVE",
    campos: [
      { id: "v", etiqueta: "Seguimiento visual", tipo: "ops", opciones: SINO },
      { id: "i", etiqueta: "Intentos de deglución", tipo: "ops", opciones: SINO },
      { id: "a", etiqueta: "Edad menor de 40 años", tipo: "ops", opciones: SINO },
      { id: "g", etiqueta: "Glasgow mayor de 10", tipo: "ops", opciones: SINO }
    ] },
  { id: "VIA_AEREA", nombre: "Score de cuidados de vía aérea", corto: "Score vía aérea", pestana: "PVE",
    campos: ACS.map(([l, d], i) => ({ id: `s${i + 1}`, etiqueta: l, tipo: "ops" as const, min: 0, max: 3, opciones: d.map((t, v) => ({ val: v, label: `${v} · ${t}` })) })) },
  // --- Imagen ---
  { id: "ECOGRAFIA", nombre: "Ecografía muscular, diafragmática y pulmonar", corto: "Ecografía", pestana: "IMAGEN",
    campos: [
      num("cd", "Cuádriceps derecho", "mm", { max: 100 }), num("ci", "Cuádriceps izquierdo", "mm", { max: 100 }),
      { id: "hk", etiqueta: "Heckmatt", tipo: "ops", opciones: [{ val: 1, label: "I" }, { val: 2, label: "II" }, { val: 3, label: "III" }, { val: 4, label: "IV" }] },
      num("gr", "Grosor diafragmático", "mm", { max: 20 }),
      num("fd", "Fracción de engrosamiento derecha", "%", { max: 300 }), num("fi", "Fracción de engrosamiento izquierda", "%", { max: 300 }),
      num("ed", "Excursión derecha", "cm", { max: 15 }), num("ei", "Excursión izquierda", "cm", { max: 15 }),
      { id: "h", etiqueta: "Hallazgos pulmonares", tipo: "chk", opciones: HALLAZGOS_ECO.map((label) => ({ val: 1, label })) }
    ] },
  // --- Versiones anteriores: se leen, ya no se ofrecen ---
  { id: "FLUJO_PICO_TOS", nombre: "Flujo pico de tos", corto: "Flujo pico de tos", pestana: "PVE", oculta: true, campos: [num("pef", "Flujo pico de tos", "L/min")] },
  { id: "DEGLUCION", nombre: "Deglución", corto: "Deglución", pestana: "PVE", oculta: true,
    campos: [{ id: "nivel", etiqueta: "Deglución", tipo: "ops", opciones: [{ val: 2, label: "Presente" }, { val: 1, label: "Esporádica" }, { val: 0, label: "Ausente" }] }] }
];

export const escalaDe = (id: IdEscala): DefEscala => ESCALAS.find((e) => e.id === id)!;
export const nombreEscala = (id: IdEscala): string => ESCALAS.find((e) => e.id === id)?.nombre ?? id;
export const escalasDePestana = (p: PestanaEval): readonly DefEscala[] => ESCALAS.filter((e) => e.pestana === p && !e.oculta);

/** Los campos que se piden con esta via aerea. */
export function camposVisibles(def: DefEscala, via: ViaAerea | null): readonly CampoEscala[] {
  return def.campos.filter((c) => !c.soloVia || c.soloVia === via);
}

/** Clave guardada de una opcion marcable: "c3" es la cuarta opcion del campo "c". */
export const claveChk = (campo: string, i: number): string => `${campo}${i}`;

export type NivelInterpretacion = "good" | "warn" | "crit";

export interface ResultadoEscala {
  /** Total, o `null` si la escala no se suma o no esta completa. */
  readonly total: number | null;
  /** Se puede guardar (lo minimo esta). */
  readonly completa: boolean;
  /** Lo que falta para guardar, dicho en palabras. */
  readonly falta: string | null;
  readonly lineas: readonly string[];
  readonly interpretacion: string | null;
  readonly nivel: NivelInterpretacion | null;
  /** Campos fuera de rango. */
  readonly errores: readonly string[];
}

export interface ContextoEscala {
  /** Para la prension: los cortes dependen del sexo. */
  readonly sexo?: Sexo | null;
  readonly via?: ViaAerea | null;
}

type Valores = Readonly<Record<string, number | null | undefined>>;
const coma = (n: number): string => String(n).replace(".", ",");

export function calcularEscala(id: IdEscala, valores: Valores, ctx: ContextoEscala = {}): ResultadoEscala {
  const def = escalaDe(id);
  const v = (k: string): number | null => {
    const x = valores[k];
    return x === null || x === undefined || !Number.isFinite(x) ? null : x;
  };
  const errores = def.campos
    .filter((c) => c.tipo === "num" || (c.min !== undefined && c.tipo === "ops"))
    .filter((c) => {
      const x = v(c.id);
      if (x === null || (c.tipo === "ops" && x === NE)) return false;
      return (c.min !== undefined && x < c.min) || (c.max !== undefined && x > c.max);
    })
    .map((c) => `${c.etiqueta}: fuera de rango`);
  const r = (p: Partial<ResultadoEscala>): ResultadoEscala => ({ total: null, completa: true, falta: null, lineas: [], interpretacion: null, nivel: null, errores, ...p });
  const incompleto = (falta: string, extra: Partial<ResultadoEscala> = {}): ResultadoEscala => r({ completa: false, falta, ...extra });
  const ids = (pref: RegExp): string[] => def.campos.map((c) => c.id).filter((k) => pref.test(k));

  switch (id) {
    case "FRAGILIDAD": {
      const n = v("nivel");
      if (n === null) return incompleto("el nivel de fragilidad (1 a 9)");
      const e = ECF_NIVELES.find((x) => x.nivel === n);
      return r({ total: n, lineas: [`ECF ${n}${e ? ` · ${e.nombre}` : ""}`], interpretacion: e?.nombre ?? null, nivel: n <= 3 ? "good" : n <= 6 ? "warn" : "crit" });
    }
    case "BARTHEL": {
      const dados = def.campos.filter((c) => v(c.id) !== null);
      const tot = dados.reduce((s, c) => s + (v(c.id) ?? 0), 0);
      if (dados.length < def.campos.length) return incompleto(`las 10 actividades (van ${dados.length})`, { lineas: [`Parcial ${tot}`] });
      const ip: [string, NivelInterpretacion] = tot <= 20 ? ["Dependencia total", "crit"] : tot <= 60 ? ["Dependencia severa", "crit"] : tot <= 90 ? ["Dependencia moderada", "warn"] : tot <= 99 ? ["Dependencia leve", "warn"] : ["Independiente", "good"];
      return r({ total: tot, lineas: [`Barthel previo ${tot}/100`], interpretacion: ip[0], nivel: ip[1] });
    }
    case "CHARLSON": {
      const sel = CHARLSON.map((o, i) => (v(claveChk("c", i)) ? o.val : 0));
      const tot = sel.reduce((s, x) => s + x, 0);
      const n = sel.filter((x) => x > 0).length;
      const ip: [string, NivelInterpretacion] = tot <= 1 ? ["Sin comorbilidad relevante", "good"] : tot === 2 ? ["Comorbilidad baja", "warn"] : ["Comorbilidad alta", "crit"];
      return r({ total: tot, lineas: [`Charlson ${tot} ${tot === 1 ? "pt" : "pts"} sin edad`, `${n} ${n === 1 ? "comorbilidad" : "comorbilidades"}; la edad suma +1 por década desde los 50 y se agrega en el PC`], interpretacion: ip[0], nivel: ip[1] });
    }
    case "APACHE_II": {
      const det = puntosApache({ temp: v("temp"), pam: v("pam"), fc: v("fc"), fr: v("fr"), fio2: v("fio2"), pao2: v("pao2"), paco2: v("paco2"), ph: v("ph"),
        na: v("na"), k: v("k"), crea: v("crea"), ira: v("ira"), hto: v("hto"), leu: v("leu"), gcs: v("gcs"), edad: v("edad"), cronica: v("cronica") });
      if (det.faltan.length) return incompleto(det.faltan.join(", "));
      const t = det.total!;
      return r({ total: t, lineas: [`APACHE II ${t}`, `Fisiológico ${det.aps} · edad ${det.edad} · crónico ${det.cronica}`],
        interpretacion: t < 10 ? "Gravedad baja" : t < 20 ? "Gravedad moderada" : t < 30 ? "Gravedad alta" : "Gravedad muy alta", nivel: t < 10 ? "good" : t < 20 ? "warn" : "crit" });
    }
    case "SOFA": {
      const det = puntosSofa({ pafi: v("pafi"), sop: v("sop"), plaq: v("plaq"), bili: v("bili"), cv: v("cv"), gcs: v("gcs"), crea: v("crea"), diu: v("diu") });
      if (det.faltan.length) return incompleto(det.faltan.join(", "));
      const t = det.total!;
      const s = det.sistemas;
      return r({ total: t, lineas: [`SOFA ${t}`, `Resp ${s.resp} · Coag ${s.coag} · Hígado ${s.higado} · CV ${s.cv} · SNC ${s.snc} · Renal ${s.renal}`],
        interpretacion: t < 6 ? "Disfunción leve" : t < 12 ? "Disfunción moderada" : "Disfunción severa", nivel: t < 6 ? "good" : t < 12 ? "warn" : "crit" });
    }
    case "CAM_ICU": {
      // Positivo = rasgo 1 Y rasgo 2 Y (rasgo 3 O rasgo 4). Total: 1 positivo, 0 negativo.
      if (v("ne") === 1) return r({ lineas: ["CAM-ICU no evaluable"], interpretacion: "No evaluable" });
      if (v("ne") === null) return incompleto("si se puede evaluar");
      const [a, b, c, d] = ["r1", "r2", "r3", "r4"].map(v);
      const neg = r({ total: 0, lineas: ["CAM-ICU negativo"], interpretacion: "Sin delirio", nivel: "good" });
      if (a === 0 || b === 0) return neg;
      if (a === null || b === null) return incompleto("los rasgos 1 y 2");
      if (c === 1 || d === 1) return r({ total: 1, lineas: ["CAM-ICU positivo"], interpretacion: "Delirio", nivel: "crit" });
      if (c === 0 && d === 0) return neg;
      return incompleto("los rasgos 3 y 4");
    }
    case "GSA": {
      const f = (id: string, et: string): string | null => { const x = v(id); return x === null ? null : `${et} ${String(x).replace(".", ",")}`; };
      const partes = [f("ph", "pH"), f("pao2", "PaO₂"), f("paco2", "PaCO₂"), f("hco3", "HCO₃"), f("eb", "EB"), f("lact", "Lactato"), f("sao2", "SaO₂"), f("fio2", "FiO₂"), f("pafi", "PaFi"), f("hb", "Hb"), f("k", "K"), f("pcr", "PCR"), f("leuco", "Leucocitos")].filter((x): x is string => !!x);
      if (!partes.length) return incompleto("al menos un valor (puede ser solo la PaFi)");
      const pafi = v("pafi");
      return r({ total: pafi, lineas: [partes.join(" · ")], interpretacion: pafi !== null ? (pafi < 100 ? "PaFi < 100" : pafi < 200 ? "PaFi < 200" : pafi < 300 ? "PaFi < 300" : "PaFi ≥ 300") : "", nivel: pafi !== null && pafi < 200 ? "crit" : pafi !== null && pafi < 300 ? "warn" : "good" });
    }
    case "S5Q": {
      // De Jonghe: una orden cumplida = 1 punto; 3 o más = coopera (puede evaluarse MRC/FSS).
      const vs = ["q1", "q2", "q3", "q4", "q5"].map(v);
      if (vs.some((x) => x === null)) return incompleto("las 5 órdenes");
      const tot = vs.reduce<number>((a, b) => a + (b ?? 0), 0);
      return r({ total: tot, lineas: [`S5Q ${tot}/5`], interpretacion: tot >= 3 ? "Coopera" : "No coopera", nivel: tot >= 3 ? "good" : "warn" });
    }
    case "MRC_SS": {
      const d = ids(/d$/), i = ids(/i$/);
      const vals = [...d, ...i].map(v);
      const declarados = vals.filter((x) => x !== null).length;
      const ne = vals.filter((x) => x === NE).length;
      const sum = (ks: string[]): number => ks.reduce((s, k) => s + Math.max(0, v(k) ?? 0), 0);
      if (declarados < 12) return incompleto(`los 12 movimientos (van ${declarados})`, { lineas: [`Parcial der. ${sum(d)} · izq. ${sum(i)}`] });
      if (ne > 0) return r({ lineas: [`Subtotal der. ${sum(d)}/30 · izq. ${sum(i)}/30`, `${ne} NE: sin total`] });
      const tot = sum(d) + sum(i);
      const ip: [string, NivelInterpretacion] = tot < 36 ? ["DAUCI severa (< 36)", "crit"] : tot < 48 ? ["DAUCI (< 48)", "warn"] : ["Sin DAUCI", "good"];
      const asim = Math.abs(sum(d) - sum(i));
      return r({ total: tot, lineas: [`Subtotal der. ${sum(d)}/30 · izq. ${sum(i)}/30`, `MRC-ss ${tot}/60`, ...(asim >= 6 ? [`Asimetría de ${asim} puntos entre lados`] : [])], interpretacion: ip[0], nivel: ip[1] });
    }
    case "FSS_ICU": {
      const vals = def.campos.map((c) => v(c.id));
      const declarados = vals.filter((x) => x !== null).length;
      const con = vals.filter((x): x is number => x !== null && x !== NE);
      const ne = vals.filter((x) => x === NE).length;
      const suma = con.reduce((s, x) => s + x, 0);
      if (declarados < 5) return incompleto(`las 5 actividades (van ${declarados})`, { lineas: [`Parcial ${suma}`] });
      // Manual: hasta 2 NE se imputan con el promedio de las puntuadas; con mas de 2 no hay total.
      if (ne > 2 || con.length === 0) return r({ lineas: [`${ne} NE: el manual permite promediar hasta 2, no hay total`] });
      const tot = ne === 0 ? suma : Math.round(suma + ne * (suma / con.length));
      const ip: [string, NivelInterpretacion] = tot <= 10 ? ["Dependencia severa", "crit"] : tot <= 20 ? ["Dependencia moderada", "warn"] : tot < 27 ? ["Asistencia mínima", "warn"] : ["Independencia funcional", "good"];
      return r({ total: tot, lineas: [`FSS-ICU ${tot}/35`, ...(ne > 0 ? [`${ne} NE imputado${ne > 1 ? "s" : ""} con el promedio ${coma(Math.round((suma / con.length) * 10) / 10)}`] : [])], interpretacion: ip[0], nivel: ip[1] });
    }
    case "CPAX": {
      const vals = def.campos.map((c) => v(c.id));
      const n = vals.filter((x) => x !== null).length;
      const suma = vals.reduce<number>((s, x) => s + (x ?? 0), 0);
      if (n < 10) return incompleto(`los 10 dominios (van ${n})`, { lineas: [`Parcial ${suma}`] });
      return r({ total: suma, lineas: [`CPAx ${suma}/50`] });
    }
    case "IMS": {
      const n = v("nivel");
      if (n === null) return incompleto("el nivel de movilidad (0 a 10)");
      const ip: [string, NivelInterpretacion] = n <= 2 ? ["En cama", "warn"] : n <= 5 ? ["Fuera de la cama, sin marcha", "warn"] : ["Marcha", "good"];
      return r({ total: n, lineas: [`IMS ${n} · ${IMS[n] ?? ""}`], interpretacion: ip[0], nivel: ip[1] });
    }
    case "DINAMOMETRIA": {
      const x = v("kg");
      if (x === null) return incompleto("la prensión en kg");
      if (!ctx.sexo) return r({ total: x, lineas: [`Prensión ${coma(x)} kg`, "Sin sexo en el episodio no se interpreta (corte 11 kg hombre, 7 kg mujer)"] });
      const cut = ctx.sexo === "M" ? 11 : 7;
      const ip: [string, NivelInterpretacion] = x < cut * 0.5 ? [`DAUCI severa (corte ${cut} kg)`, "crit"] : x < cut ? [`DAUCI (corte ${cut} kg)`, "warn"] : [`Normal (≥ ${cut} kg)`, "good"];
      return r({ total: x, lineas: [`Prensión ${coma(x)} kg`], interpretacion: ip[0], nivel: ip[1] });
    }
    case "FUERZA_RESPIRATORIA": {
      const p = v("pim");
      const pem = v("pem");
      // Registros de una version anterior traian PEF, engrosamiento y excursion.
      const viejos = (["pef", "fed", "exc"] as const).filter((k) => v(k) !== null).map((k) => `${k.toUpperCase()} ${coma(v(k)!)}`);
      if (p === null) return viejos.length ? r({ lineas: viejos }) : incompleto("la Pimáx");
      const pim = Math.abs(p);
      const ip: [string, NivelInterpretacion] = pim < 30 ? ["Debilidad muscular respiratoria", "crit"] : pim < 80 ? ["Disminuida respecto de lo normal", "warn"] : ["Normal", "good"];
      const cargas = INTENSIDADES_PIM.map((pc) => `${pc}% ${Math.round((pim * pc) / 100)}`).join(" · ");
      return r({ total: pim, lineas: [`Pimáx ${pim} cmH₂O${pem !== null ? ` · PEM ${Math.abs(pem)}` : ""}`, `Cargas (cmH₂O): ${cargas}`, ...viejos], interpretacion: ip[0], nivel: ip[1] });
    }
    case "TOS_DEGLUCION": {
      const p: string[] = [];
      let ip: [string, NivelInterpretacion] | null = null;
      const pcf = v("pcf");
      if (pcf !== null) {
        p.push(`PCF ${coma(pcf)} L/min`);
        ip = pcf < 60 ? ["Tos ineficaz (< 60 L/min)", "crit"] : pcf < 160 ? ["Tos débil (60 a 159 L/min)", "warn"] : ["Tos eficaz (≥ 160 L/min)", "good"];
      }
      const deg = v("deg");
      if (deg !== null) p.push(`deglución ${(OPCIONES_DEGLUCION_EVAL.find((o) => o.val === deg)?.label ?? "").toLowerCase()}`);
      const bdt = v("bdt");
      if (bdt !== null) p.push(`BDT ${bdt ? "+" : "-"}`);
      const ptt = v("ptt");
      if (ptt !== null) p.push(`PTT ${coma(ptt)} cmH₂O (${ptt <= 10 ? "permeable" : ptt <= 12 ? "límite" : "sugiere obstrucción o cánula grande"})`);
      if (p.length === 0) return incompleto("al menos un dato");
      return r({ total: pcf, lineas: [p.join(" · ")], interpretacion: ip?.[0] ?? null, nivel: ip?.[1] ?? null });
    }
    case "VISAGE": {
      const vals = ["v", "i", "a", "g"].map(v);
      const n = vals.filter((x) => x !== null).length;
      const tot = vals.reduce<number>((s, x) => s + (x ?? 0), 0);
      if (n < 4) return incompleto(`los 4 ítems (van ${n})`, { lineas: [`Parcial ${tot}`] });
      return r({ total: tot, lineas: [`VISAGE ${tot}/4`], interpretacion: tot >= 3 ? "≥ 3: alta probabilidad de extubación exitosa" : "< 3: menor probabilidad de éxito", nivel: tot >= 3 ? "good" : "warn" });
    }
    case "VIA_AEREA": {
      // Version anterior: un puntaje suelto.
      const viejo = v("puntaje");
      if (viejo !== null && def.campos.every((c) => v(c.id) === null)) return r({ total: viejo, lineas: [`Score vía aérea ${viejo}`] });
      const vals = def.campos.map((c) => v(c.id));
      const n = vals.filter((x) => x !== null).length;
      const tot = vals.reduce<number>((s, x) => s + (x ?? 0), 0);
      if (n < 6) return incompleto(`los 6 ítems (van ${n})`, { lineas: [`Parcial ${tot}`] });
      return r({ total: tot, lineas: [`Score vía aérea ${tot}/18`, "Más puntos, más carga de secreciones y peor protección de la vía aérea"] });
    }
    case "ECOGRAFIA": {
      const p: string[] = [];
      const alerta: string[] = [];
      const nombre: Record<string, string> = { cd: "Cuádriceps D", ci: "Cuádriceps I", gr: "Grosor diafr.", fd: "FED D", fi: "FED I", ed: "Excursión D", ei: "Excursión I" };
      const unidad: Record<string, string> = { cd: " mm", ci: " mm", gr: " mm", fd: " %", fi: " %", ed: " cm", ei: " cm" };
      for (const k of ["cd", "ci"]) if (v(k) !== null) p.push(`${nombre[k]} ${coma(v(k)!)}${unidad[k]}`);
      const hk = v("hk");
      if (hk !== null) p.push(`Heckmatt ${["", "I", "II", "III", "IV"][hk] ?? hk}`);
      for (const k of ["gr", "fd", "fi", "ed", "ei"]) if (v(k) !== null) p.push(`${nombre[k]} ${coma(v(k)!)}${unidad[k]}`);
      for (const k of ["fd", "fi"]) if (v(k) !== null && v(k)! < 20) alerta.push(`FED ${k === "fd" ? "D" : "I"} < 20 %`);
      for (const k of ["ed", "ei"]) if (v(k) !== null && v(k)! < 1) alerta.push(`excursión ${k === "ed" ? "D" : "I"} < 1 cm`);
      HALLAZGOS_ECO.forEach((h, i) => { if (v(claveChk("h", i))) p.push(h); });
      if (p.length === 0) return incompleto("al menos un dato o un hallazgo (o escríbelo en la nota)");
      return r({ lineas: [p.join(" · ")], ...(alerta.length ? { interpretacion: `Sugiere disfunción diafragmática: ${alerta.join(", ")}`, nivel: "crit" as const } : {}) });
    }
    case "FLUJO_PICO_TOS": {
      const x = v("pef");
      return x === null ? incompleto("el flujo pico") : r({ total: x, lineas: [`${x} L/min`] });
    }
    case "DEGLUCION": {
      const x = v("nivel");
      const l = def.campos[0]?.opciones?.find((o) => o.val === x)?.label;
      return x === null ? incompleto("la deglución") : r({ lineas: l ? [l] : [] });
    }
  }
}

export const LARGO_MAX_NOTA_EVALUACION = 300;

/**
 * Una linea para la nota y las listas: "MRC-ss 52/60 · Sin DAUCI", "Fragilidad: ECF 5 ·
 * Vive con fragilidad leve". Con nota clinica, va al final: "… · nota".
 */
export function resumenEvaluacion(id: IdEscala, valores: Valores, total: number | null, nota = "", ctx: ContextoEscala = {}): string {
  const n = nota.trim();
  const def = ESCALAS.find((e) => e.id === id);
  if (!def) return `${id}${total !== null ? `: ${total}` : ""}${n ? ` · ${n}` : ""}`;
  const r = calcularEscala(id, valores, ctx);
  // La linea con el total ("MRC-ss 52/60") si la hay; si no, la primera.
  const cuerpo = r.lineas.find((l) => l.startsWith(def.corto)) ?? r.lineas[0] ?? (total !== null ? String(total) : "registrada");
  const conNombre = cuerpo.startsWith(def.corto) ? cuerpo : `${def.corto}: ${cuerpo}`;
  const interp = r.interpretacion && !conNombre.includes(r.interpretacion) ? ` · ${r.interpretacion}` : "";
  return `${conNombre}${interp}${n ? ` · ${n}` : ""}`;
}

/**
 * La hora REAL de una evaluacion, escrita como "HH:MM", llevada a un momento completo.
 * Una hora posterior a la actual es del dia anterior (una evaluacion de las 23:50 anotada
 * a las 00:10). No se acepta mas de `maxHorasAtras` hacia atras: eso ya no es "minutos antes".
 */
export function momentoDeEvaluacion(hora: string, ahora: Date, maxHorasAtras = 12): Date | null {
  const m = /^(\d{1,2}):(\d{2})$/.exec(hora.trim());
  if (!m) return null;
  const h = Number(m[1]);
  const min = Number(m[2]);
  if (h > 23 || min > 59) return null;
  let t = new Date(ahora.getFullYear(), ahora.getMonth(), ahora.getDate(), h, min);
  if (t.getTime() > ahora.getTime() + 60_000) t = new Date(t.getTime() - 24 * 3600_000);
  if (ahora.getTime() - t.getTime() > maxHorasAtras * 3600_000) return null;
  return t;
}

/**
 * La hora real escrita (al minuto) con los segundos del momento en que se anota, para que dos
 * registros del mismo minuto queden en el orden en que se hicieron. Nunca despues de `ahora`.
 */
export function momentoPreciso(real: Date, ahora: Date): Date {
  const t = new Date(real.getTime() + ahora.getSeconds() * 1000 + ahora.getMilliseconds());
  return t.getTime() > ahora.getTime() ? ahora : t;
}


// ---------------------------------------------------------------------------
// APACHE II y SOFA (6-dic-2026). Funciones puras, una por escala: con un dato que falta NO hay total
// (el registro se rechaza: una puntuación incompleta no se guarda como resultado válido).
// ---------------------------------------------------------------------------

type DatoN = number | null | undefined;
const tramo = (x: number, cortes: readonly (readonly [number, number])[], resto: number): number => {
  for (const [desde, pts] of cortes) if (x >= desde) return pts;
  return resto;
};

/** Presión atmosférica de Coquimbo (nivel del mar) para el gradiente alvéolo-arterial. */
export const PATM_MMHG = 760;

export interface DetalleApache { readonly total: number | null; readonly aps: number; readonly edad: number; readonly cronica: number; readonly faltan: readonly string[]; readonly puntos: Readonly<Record<string, number>> }

/** APACHE II (Knaus WA et al., Crit Care Med 1985). Peores valores de las primeras 24 h en UCI. */
export function puntosApache(d: Readonly<Record<string, DatoN>>): DetalleApache {
  const faltan: string[] = [];
  const nom: Record<string, string> = { temp: "temperatura", pam: "PAM", fc: "frecuencia cardíaca", fr: "frecuencia respiratoria", fio2: "FiO₂", pao2: "PaO₂",
    paco2: "PaCO₂", ph: "pH", na: "sodio", k: "potasio", crea: "creatinina", ira: "si hay insuficiencia renal aguda", hto: "hematocrito", leu: "leucocitos",
    gcs: "Glasgow", edad: "edad", cronica: "salud crónica" };
  for (const k of Object.keys(nom)) { const x = d[k]; if (x === null || x === undefined || !Number.isFinite(x)) faltan.push(nom[k]!); }
  // Con FiO2 < 50 % no se necesita la PaCO2 (se puntúa la PaO2): no se pide como faltante.
  const fio2 = d["fio2"];
  if (typeof fio2 === "number" && fio2 < 50) { const i = faltan.indexOf("PaCO₂"); if (i >= 0) faltan.splice(i, 1); }
  if (faltan.length) return { total: null, aps: 0, edad: 0, cronica: 0, faltan, puntos: {} };
  const n = (k: string): number => d[k] as number;
  const p: Record<string, number> = {};
  const t = n("temp");
  p["temp"] = t >= 41 ? 4 : t >= 39 ? 3 : t >= 38.5 ? 1 : t >= 36 ? 0 : t >= 34 ? 1 : t >= 32 ? 2 : t >= 30 ? 3 : 4;
  p["pam"] = tramo(n("pam"), [[160, 4], [130, 3], [110, 2], [70, 0], [50, 2]], 4);
  p["fc"] = tramo(n("fc"), [[180, 4], [140, 3], [110, 2], [70, 0], [55, 2], [40, 3]], 4);
  p["fr"] = tramo(n("fr"), [[50, 4], [35, 3], [25, 1], [12, 0], [10, 1], [6, 2]], 4);
  if (n("fio2") >= 50) {
    const aado2 = (n("fio2") / 100) * (PATM_MMHG - 47) - n("paco2") / 0.8 - n("pao2");
    p["oxi"] = tramo(aado2, [[500, 4], [350, 3], [200, 2]], 0);
  } else {
    p["oxi"] = tramo(n("pao2"), [[71, 0], [61, 1], [55, 3]], 4);
  }
  const ph = n("ph");
  p["ph"] = ph >= 7.7 ? 4 : ph >= 7.6 ? 3 : ph >= 7.5 ? 1 : ph >= 7.33 ? 0 : ph >= 7.25 ? 2 : ph >= 7.15 ? 3 : 4;
  p["na"] = tramo(n("na"), [[180, 4], [160, 3], [155, 2], [150, 1], [130, 0], [120, 2], [111, 3]], 4);
  p["k"] = tramo(n("k"), [[7, 4], [6, 3], [5.5, 1], [3.5, 0], [3, 1], [2.5, 2]], 4);
  const pc = tramo(n("crea"), [[3.5, 4], [2, 3], [1.5, 2], [0.6, 0]], 2);
  p["crea"] = n("ira") === 1 ? pc * 2 : pc;
  p["hto"] = tramo(n("hto"), [[60, 4], [50, 2], [46, 1], [30, 0], [20, 2]], 4);
  p["leu"] = tramo(n("leu"), [[40, 4], [20, 2], [15, 1], [3, 0], [1, 2]], 4);
  p["gcs"] = 15 - Math.round(n("gcs"));
  const aps = Object.values(p).reduce((a, b) => a + b, 0);
  const e = n("edad");
  const pe = e >= 75 ? 6 : e >= 65 ? 5 : e >= 55 ? 3 : e >= 45 ? 2 : 0;
  const cr = n("cronica");
  return { total: aps + pe + cr, aps, edad: pe, cronica: cr, faltan: [], puntos: p };
}

export interface DetalleSofa { readonly total: number | null; readonly faltan: readonly string[]; readonly sistemas: { readonly resp: number; readonly coag: number; readonly higado: number; readonly cv: number; readonly snc: number; readonly renal: number } }

/** SOFA (Vincent JL et al., Intensive Care Med 1996). Peor valor de las últimas 24 h. */
export function puntosSofa(d: Readonly<Record<string, DatoN>>): DetalleSofa {
  const nom: Record<string, string> = { pafi: "PaO₂/FiO₂", sop: "si tiene soporte ventilatorio", plaq: "plaquetas", bili: "bilirrubina", cv: "cardiovascular", gcs: "Glasgow", crea: "creatinina" };
  const faltan = Object.keys(nom).filter((k) => { const x = d[k]; return x === null || x === undefined || !Number.isFinite(x); }).map((k) => nom[k]!);
  const vacio = { resp: 0, coag: 0, higado: 0, cv: 0, snc: 0, renal: 0 };
  if (faltan.length) return { total: null, faltan, sistemas: vacio };
  const n = (k: string): number => d[k] as number;
  const pafi = n("pafi");
  let resp = pafi >= 400 ? 0 : pafi >= 300 ? 1 : 2;
  // 3 y 4 exigen soporte ventilatorio; sin él, una PaFi < 200 queda en 2.
  if (n("sop") === 1 && pafi < 200) resp = pafi < 100 ? 4 : 3;
  const coag = tramo(n("plaq"), [[150, 0], [100, 1], [50, 2], [20, 3]], 4);
  const b = n("bili");
  const higado = b >= 12 ? 4 : b >= 6 ? 3 : b >= 2 ? 2 : b >= 1.2 ? 1 : 0;
  const cv = Math.max(0, Math.min(4, Math.round(n("cv"))));
  const g = n("gcs");
  const snc = g >= 15 ? 0 : g >= 13 ? 1 : g >= 10 ? 2 : g >= 6 ? 3 : 4;
  const c = n("crea");
  let renal = c >= 5 ? 4 : c >= 3.5 ? 3 : c >= 2 ? 2 : c >= 1.2 ? 1 : 0;
  const diu = d["diu"];
  if (typeof diu === "number" && Number.isFinite(diu)) renal = Math.max(renal, diu < 200 ? 4 : diu < 500 ? 3 : 0);
  const sistemas = { resp, coag, higado, cv, snc, renal };
  return { total: resp + coag + higado + cv + snc + renal, faltan: [], sistemas };
}
