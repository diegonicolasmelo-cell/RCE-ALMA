/**
 * Entidades del dominio clinico UPC-Pulse.
 *
 * Cuatro entidades separadas (docs/PLAN-MAESTRO.md cap. 4):
 *   Episodio       estado que persiste entre controles (incluida la via aerea)
 *   Control        observacion inmutable en un instante
 *   EventoClinico  lo que rompe la rutina; es lo unico que muta la via aerea
 *   ValidacionApk  pauta de seguridad firmada una vez por turno
 */

/** Valor fisiologico medido. `null` = no medido (nunca 0 por defecto). */
import type { CategoriaRem, MotivoCambioEquipo, MotivoEgreso, RangoEdad } from "./catalogos";

export type Medicion = number | null;
/** Identificador opaco generado en el cliente. Permite sincronia idempotente. */
export type Uuid = string;
/** Hora local en formato HH:mm. */
export type HoraHHMM = string;

// ---------------------------------------------------------------------------
// Via aerea
// ---------------------------------------------------------------------------

export type ViaAerea = "TET" | "TQT" | "NATURAL";
export type Sexo = "M" | "F";
export type OrigenTalla = "MEDIDA" | "ESTIMADA";

// ---------------------------------------------------------------------------
// Ventilacion: lo programado y lo que realmente hace el paciente
// ---------------------------------------------------------------------------

/**
 * Nomenclatura de la unidad. Que modos se ofrecen depende de la via aerea
 * (catalogos.MODALIDADES_POR_VIA): con via natural, oxigenoterapia y VNI; con TET, los
 * modos ventilatorios y el tubo T / HME; con TQT, ademas alto flujo por TQT, S/T y AVAPS.
 */
export const MODALIDADES = [
  "ACVC",
  "PCV",
  "CPAP_PS",
  "TUBO_T",
  /** Valvula de fonacion sobre la TQT (desconexion del ventilador), con O2 adicional en L/min. */
  "VALVULA_FONACION",
  "CNAF_TQT",
  "O2_NARICERA",
  "O2_MASCARILLA",
  "O2_VENTURI",
  "O2_RESERVORIO",
  "CNAF",
  "VNI_CPAP",
  "VNI_ST",
  "AVAPS",
  /** Sin O2 adicional ni soporte: via natural (p. ej. el postoperado de pabellon, 19-nov-2026) o TQT (22-nov-2026). */
  "AIRE_AMBIENTE"
] as const;
export type Modalidad = (typeof MODALIDADES)[number];

/** Modalidades controladas: en ellas la asincronia contamina el plateau. */
export const MODALIDADES_CONTROLADAS: readonly Modalidad[] = ["ACVC", "PCV"];

export type CampoVent =
  | "frProgramada"
  | "vtProgramado"
  | "flujo"
  | "ti"
  | "presion"
  | "peep"
  | "fio2"
  | "frTotal"
  | "vtEspirado"
  | "pPico"
  | "pPlateau"
  | "pMedia"
  /** Solo en modalidades controladas (ACVC, PCV). */
  | "autoPeep"
  /** Volumen minuto espirado leido del ventilador. */
  | "volMinuto"
  /** Temperatura programada del humidificador (CNAF). */
  | "temperatura"
  /** Fuga de la interfaz (VNI), L/min. */
  | "fuga"
  /** IPAP maxima (AVAPS). La minima va en `presion`. */
  | "presionMax"
  /** Relacion I:E leida del ventilador, como el numero despues de «1:» (p. ej. 2,5 = 1:2,5). */
  | "ie"
  /** Compliance estatica leida del ventilador (ml/cmH2O). Se anota; no se calcula. */
  | "compliance"
  /** 30-nov-2026 (Diego): presión de vía aérea con la válvula ocluida (cmH₂O); corte 12 para la tolerancia. */
  | "pOclusion";

export const CAMPOS_VENT: readonly CampoVent[] = [
  "frProgramada",
  "vtProgramado",
  "flujo",
  "ti",
  "presion",
  "peep",
  "fio2",
  "frTotal",
  "vtEspirado",
  "pPico",
  "pPlateau",
  "pMedia",
  "autoPeep",
  "volMinuto",
  "temperatura",
  "fuga",
  "presionMax",
  "ie",
  "compliance",
  "pOclusion"
];

/**
 * Parametros ventilatorios de un control. `presion` es la presion de control
 * (PCV) o de soporte (CPAP+PS). Los campos que no aplican a la modalidad quedan
 * en null (ver catalogos.CAMPOS_POR_MODALIDAD).
 */
export type Ventilacion = Readonly<Record<CampoVent, Medicion>> & {
  readonly modalidad: Modalidad;
  /** Asincronia paciente-ventilador. En modalidad controlada invalida plateau. */
  readonly asincronico: boolean;
  /** Uso de musculatura accesoria (se registra en CNAF). null = no evaluado. */
  readonly musculaturaAccesoria: boolean | null;
};

/** Mecanica del esfuerzo respiratorio y destete (panel opcional). */
export interface EsfuerzoRespiratorio {
  readonly p01: Medicion;
  readonly nif: Medicion;
  readonly pOcc: Medicion;
  readonly pMus: Medicion;
  readonly pmi: Medicion;
  readonly pim: Medicion;
  /** Flujo pico de tos (L/min). Corte institucional 55-60 para extubacion. */
  readonly pcf: Medicion;
}

// ---------------------------------------------------------------------------
// Infusiones: sedoanalgesia y fármacos cardiovasculares, mismo modelo
// ---------------------------------------------------------------------------

export type IdSedante = "fentanilo" | "propofol" | "midazolam" | "dexmedetomidina" | "lorazepam";
export type IdCardiovascular =
  | "noradrenalina"
  | "adrenalina"
  | "vasopresina"
  | "dobutamina"
  | "milrinona"
  | "amiodarona"
  | "nitroglicerina";
/** Bloqueo neuromuscular: misma tarjeta que las demas infusiones (Iniciar, dosis, Suspender). */
export type IdBnm = "rocuronio" | "vecuronio" | "atracurio";
export type IdInfusion = IdSedante | IdCardiovascular | IdBnm;

/** Una infusion en curso. Si un farmaco no esta en el mapa, esta suspendido. */
export interface InfusionEnCurso {
  readonly dosis: number;
  /** Escalon de titulacion 1-6, o null si se uso dosis libre. */
  readonly escalon: number | null;
}
export type Infusiones = Readonly<Partial<Record<IdInfusion, InfusionEnCurso>>>;

export type NivelRiesgoDva = "SIN_DVA" | "BAJA" | "MEDIA" | "ALTA";

// ---------------------------------------------------------------------------
// Conciencia
// ---------------------------------------------------------------------------

/** Escala SAS 1-7. Se pide cuando hay sedoanalgesia en curso. */
export type ValorSas = 1 | 2 | 3 | 4 | 5 | 6 | 7;
/** Estado de vigilia: alternativa al SAS cuando NO hay sedoanalgesia. */
export type EstadoVigilia = "VIGIL_ALERTA" | "SOMNOLIENTO" | "ESTUPOROSO" | "COMA";

export interface Glasgow {
  readonly ocular: 1 | 2 | 3 | 4;
  readonly verbal: 1 | 2 | 3 | 4 | 5;
  readonly motora: 1 | 2 | 3 | 4 | 5 | 6;
}

// ---------------------------------------------------------------------------
// Kinesiterapia
// ---------------------------------------------------------------------------

/** NINGUNA = se evaluo y no hay secreciones (la cantidad y la reologia quedan sin efecto). */
export type AspectoSecreciones =
  | "NINGUNA"
  | "MUCOSA"
  | "MUCOSA_ROSADA"
  | "MUCOPURULENTA"
  | "PURULENTA"
  | "HEMATICA"
  | "MUCOHEMATICA"
  | "MUCOPURULENTA_TINTE_HEMATICO"
  | "HEMOPURULENTA"
  | "HERRUMBROSA"
  | "CARBONIZADA"
  | "BILIOSA"
  | "CONTENIDO_ALIMENTICIO"
  | "MUCOSA_TINTE_AZUL"
  | "MUCOPURULENTA_TINTE_AZUL";
export type EficienciaTos = "EFICIENTE" | "DEFICIENTE";
export type Deglucion = "PRESENTE" | "ESPORADICA" | "AUSENTE";
export type ReologiaSecreciones = "FLUIDA" | "ESPESA" | "ADHERENTE";
/** TOSE_DEGLUTE (30-nov-2026, Diego): sin vía aérea artificial, no se aspiran: las tose, moviliza y deglute. */
export type CantidadSecreciones = "ESCASA" | "MODERADA" | "ABUNDANTE" | "TOSE_DEGLUTE";

/**
 * Cada control ES una atencion kinesica (asi se cuenta para la estadistica): no se
 * pregunta si hubo kine respiratoria ni si se aspiro.
 */
export interface KineRespiratoria {
  /** Texto libre ("crepitos bibasales, roncus"); las sugerencias solo ayudan a escribir. */
  readonly auscultacion: string;
  readonly aspecto: AspectoSecreciones | null;
  readonly reologia: ReologiaSecreciones | null;
  readonly cantidad: CantidadSecreciones | null;
  /** Manejo de secreciones: tos, flujo pico de tos (L/min) y deglucion. Se evalua, nace en blanco. */
  readonly tos: EficienciaTos | null;
  readonly flujoPicoTos: Medicion;
  readonly deglucion: Deglucion | null;
  /** 30-nov-2026: test de azul de metileno en el aspirado (con TQT). */
  readonly testAzul?: "POSITIVO" | "NEGATIVO" | null;
}

export type EstadoTerapiaFisica = "REALIZADA" | "NO" | "CONTRAINDICADA";

/** Terapia fisica: engloba kinesiterapia motora (KTM) e IMT. */
export interface TerapiaFisica {
  readonly estado: EstadoTerapiaFisica;
  readonly actividades: readonly string[];
  /** ICU Mobility Scale 0-10. */
  readonly ims: Medicion;
  readonly motivoContraindicacion: string | null;
}

// ---------------------------------------------------------------------------
// Monitoreo y equipos
// ---------------------------------------------------------------------------

/** Monitoreo del episodio: se define una vez; el control solo pide lo que esta activo. */
export interface MonitoreoEpisodio {
  readonly capnografia: boolean;
  readonly pic: boolean;
  /** Derivacion ventricular externa. */
  readonly dve: boolean;
}

export interface Neuromonitoreo {
  /** Capnografia: CO2 espirado (mmHg). */
  readonly etco2: Medicion;
  readonly pic: Medicion;
  /** Altura de la DVE (cmH2O). */
  readonly dveAlturaCmH2O: Medicion;
  readonly dveAbierta: boolean | null;
}

export type TipoEquipo = "VENTILADOR" | "VMNI" | "ALTO_FLUJO" | "HUMIDIFICADOR" | "NEBULIZADOR";

/**
 * Equipo en la sala de un paciente. Se identifica por modelo y numero ("Savina 1",
 * "Vela 8"); el numero asocia el nombre a un numero de serie. A veces conviven
 * ventilador pesado, liviano, humidificador y alto flujo en una misma unidad.
 */
export interface EquipoEnSala {
  readonly tipo: TipoEquipo;
  readonly modelo: string;
  /** `null` si el modelo es unico en la unidad (Servo U). */
  readonly numero: number | null;
  /** Equipo que da el soporte respiratorio ahora (los demas estan en la sala sin uso). */
  readonly enUso: boolean;
}

// ---------------------------------------------------------------------------
// Episodio
// ---------------------------------------------------------------------------

/**
 * Datos del paciente que viajan por el canal clinico (des-identificados).
 * La identidad vive en IdentidadPaciente, por un canal y un token distintos.
 */
export interface Episodio {
  readonly id: Uuid;
  readonly cama: string;
  /** Rango etario (nunca la edad exacta). null hasta que el PC completa la identidad. */
  readonly rangoEdad: RangoEdad | null;
  readonly sexo: Sexo;
  /** Talla para el peso ideal. Se ingresa al ingreso del paciente. */
  readonly tallaCm: number;
  readonly tallaOrigen: OrigenTalla;
  /** Categoria de ingreso del REM 28. El diagnostico escrito viaja cifrado en IdentidadPaciente. */
  readonly categoriaRem: CategoriaRem | null;
  /** Via aerea vigente. Solo un EventoClinico la muta; un Control la observa. */
  readonly viaAereaActual: ViaAerea;
  readonly calibreVia: string | null;
  readonly fijacionCm: string | null;
  /** Tipo de cánula de TQT (30-nov-2026): convencional, con puerto subglótico, XL proximal, XL distal, ajustable. */
  readonly tipoCanula?: string | null;
  /** Días de vía aérea artificial ANTES de la UCI: se anotan en el PC (RCE) y se ven aquí (30-nov-2026). */
  readonly diasViaPrevios?: number;
  /** Metas por paciente (30-nov-2026): se fijan con el engranaje de la tarjeta, en el celular o en el RCE. */
  readonly metas?: import("./metas").MetasPaciente | null;
  /**
   * Cuándo cambió la vía aérea por última vez (el `registradoEn` del evento que la cambió). 25-nov-2026:
   * un teléfono con la ficha vieja, al guardar cualquier cosa, pisaba la intubación de otro (Scarlett:
   * «la cama 1 volvía a vía aérea natural»). Al juntar copias, la vía aérea la decide este sello.
   */
  readonly viaDesde?: string;
  /** Dias de VM con que llego (solo registros antiguos). Los nuevos cuentan desde `ingresadoEn`. */
  readonly diasVM: number;
  /**
   * Cuando ingreso a la UCI (ISO). Se graba solo, con la hora en que se registra el ingreso
   * (captura en tiempo real); coordinacion lo puede corregir en el PC. Si llego con via aerea
   * artificial, es tambien la hora cero de la VM (la unidad no cuenta el tiempo en urgencia).
   */
  readonly ingresadoEn?: string;
  /**
   * Correcciones de datos mal anotados de la via aerea (calibre, cm). NO son eventos clinicos:
   * no cuentan en estadistica ni cambian los dias de VM. Quedan con quien, cuando y el valor previo.
   */
  readonly correcciones?: readonly CorreccionVia[];
  readonly equipos: readonly EquipoEnSala[];
  readonly monitoreo: MonitoreoEpisodio;
  readonly rutTitular: string;
  readonly transcritoAlma: boolean;
  readonly horaTranscripcion: HoraHHMM | null;
  readonly pendienteEntrega: string;
  /** Fase clinica en texto libre («En proceso de weaning»): abre la evolucion. Se cambia cuando cambia la fase. */
  readonly faseClinica?: string;
  readonly activo: boolean;
  /** Motivo y momento del egreso (REM 28, B.1). Solo en episodios dados de alta desde la estacion. */
  readonly egreso?: { readonly motivo: MotivoEgreso; readonly en: string; readonly destino?: string };
  /**
   * Huella de la persona para contar reingresos: se calcula en el PC con la clave de la unidad a
   * partir del RUT. No es el RUT ni se puede revertir sin esa clave; solo dice «es la misma persona».
   */
  readonly huellaPersona?: string;
  /**
   * Firma de las APK que el PC de respaldo ya guardo en su carpeta local (ids ordenados).
   * Mientras no coincida con las APK del episodio, la identidad no se borra al alta.
   * No identifica a nadie: son ids al azar.
   */
  readonly apkArchivada: string | null;
  /**
   * El episodio del RCE (PATIENT_ID, un id al azar) que corresponde a este (28-nov-2026). Con él, lo
   * hecho en el RCE se refleja aquí (alta, cambio de cama, vía aérea) y el alta del celular llega al RCE.
   */
  readonly pidRce?: string;
}

export interface CorreccionVia {
  readonly campo: "calibre" | "fijacion";
  readonly antes: string | null;
  readonly despues: string;
  /** Correo de quien corrigio. */
  readonly rutAutor: string;
  readonly registradoEn: string;
}

/** Identidad del paciente: canal propio, token de estacion, purga al alta. */
export interface IdentidadPaciente {
  readonly episodioId: Uuid;
  readonly nombre: string;
  readonly rut: string | null;
  readonly ficha: string | null;
  /** Edad exacta: viaja cifrada, solo para la estacion. La nube solo ve el rango del episodio. */
  readonly edad?: number | null;
  /** Diagnostico escrito: viaja cifrado, solo para la estacion. */
  readonly diagnostico?: string | null;
}

// ---------------------------------------------------------------------------
// Control
// ---------------------------------------------------------------------------

/**
 * Observacion inmutable en un instante. Append-only: nunca se edita ni se borra.
 * Una correccion es un control nuevo que referencia al anterior en `corrige`.
 */
export interface Control {
  readonly id: Uuid;
  readonly episodioId: Uuid;
  readonly numero: number;
  readonly hora: HoraHHMM;
  /** ISO 8601. Orden canonico para tendencias y sincronia. */
  readonly registradoEn: string;
  readonly rutAutor: string;
  readonly esControlApoyo: boolean;
  readonly corrige: Uuid | null;
  /** Evento que este control monitoriza (p. ej. una punción lumbar en que se tituló el VM). */
  readonly eventoId?: Uuid;

  readonly fc: Medicion;
  readonly pas: Medicion;
  readonly pad: Medicion;
  readonly spo2: Medicion;

  /** Via aerea observada. Se copia del episodio y no es editable en rutina. */
  readonly viaAerea: ViaAerea;
  readonly ventilacion: Ventilacion;
  readonly esfuerzo: EsfuerzoRespiratorio | null;
  /** Solo si el episodio tiene capnografia, PIC o DVE. */
  readonly neuro: Neuromonitoreo | null;

  readonly infusiones: Infusiones;
  readonly sas: ValorSas | null;
  readonly vigilia: EstadoVigilia | null;
  /** Se registra aunque haya sedacion; la nota lo marca "bajo sedacion". */
  readonly glasgow: Glasgow | null;
  /** Standardized 5 Questions (0 a 5). Nace en blanco. */
  readonly s5q: Medicion;

  readonly kineResp: KineRespiratoria;
  readonly terapiaFisica: TerapiaFisica;
  readonly observaciones: string;
}

// ---------------------------------------------------------------------------
// Eventos clinicos (union discriminada)
// ---------------------------------------------------------------------------

/** Una linea de la bitacora del codigo PCR: hora del reloj, tiempo desde el inicio y que se hizo. */
export interface EntradaBitacoraPcr {
  readonly hora: string;
  readonly transcurrido: string;
  readonly texto: string;
}

export interface EventoBase {
  readonly id: Uuid;
  readonly episodioId: Uuid;
  readonly hora: HoraHHMM;
  readonly registradoEn: string;
  readonly rutAutor: string;
  readonly comentario: string;
  /** Se registro a proposito sin control de monitorizacion: no queda pendiente. */
  readonly sinControl?: boolean;
}

/** Con que queda tras extubarse. Una autoextubacion puede terminar en reintubacion inmediata. */
export type DispositivoPosterior = "CNAF" | "VMNI" | "O2_CONVENCIONAL" | "AIRE_AMBIENTE" | "REINTUBACION_INMEDIATA";
export type MotivoAjusteTubo = "DESPLAZAMIENTO_SUPERFICIAL" | "CONTROL_RADIOLOGICO";
/** Por que se extuba sin PVE (fuera de protocolo). */
/** CRITERIO_CLINICO (Diego, 22-nov-2026): se extubó por criterio clínico o indicación médica sin hacer la PVE; es la cifra a mejorar. */
export type MotivoExtubacionSinPve = "MENOS_24H_VM" | "AET" | "VENTILACION_DOMICILIARIA" | "AGITACION_PSICOMOTORA" | "DEPENDIENTE_PRESION_POSITIVA" | "POST_PABELLON" | "CRITERIO_CLINICO" | "OTRO";
/** Por que se recambia un tubo o una canula (el paciente sigue ventilado: no es reintubacion). */
export type MotivoCambioVia = "CUFF_DANADO" | "OBSTRUCCION" | "FUGA" | "CAMBIO_CALIBRE" | "PROGRAMADO" | "OTRO";

/** Una lectura de la hoja de registro de PVE. Todo nace en blanco (null = no medido). */
export interface LecturasPve {
  readonly fc: Medicion;
  readonly pas: Medicion;
  readonly pad: Medicion;
  readonly fr: Medicion;
  readonly spo2: Medicion;
  readonly gcs: Medicion;
  /** Glasgow por componentes, como en el control: "4-T-6" (sin total). */
  readonly glasgow?: string;
  readonly volMinuto: Medicion;
  /** Vocabulario por ratificar con la jefatura (la hoja solo dice "Trabajo respiratorio"). */
  readonly trabajoResp: string;
  readonly secreciones: string;
}

/** Escalas de la hoja neuromuscular y de weaning. Ver evaluaciones.ts. */
export type IdEscala =
  | "MRC_SS"
  | "FSS_ICU"
  | "CPAX"
  | "IMS"
  | "DINAMOMETRIA"
  | "FUERZA_RESPIRATORIA"
  | "TOS_DEGLUCION"
  | "VISAGE"
  | "VIA_AEREA"
  | "ECOGRAFIA"
  | "FRAGILIDAD"
  | "BARTHEL"
  | "CHARLSON"
  /** Delirio (25-nov-2026, Diego: «CAM-ICU debería anotarse como evaluación»). */
  | "CAM_ICU"
  /** Cooperación S5Q (29-nov-2026, Diego: «S5Q vuelve al celular»): 5 órdenes, 0 a 5; ≥3 coopera. */
  | "S5Q"
  /** Gasometría arterial (30-nov-2026, Diego: «anotar una gasometría… y que se traspase al RCE»). */
  | "GSA"
  /** Gravedad (6-dic-2026): solo las completa el perfil médico; todos los perfiles clínicos las consultan. */
  | "APACHE_II"
  | "SOFA"
  /** De una version anterior: se leen, ya no se ofrecen. */
  | "FLUJO_PICO_TOS"
  | "DEGLUCION";

/** Niveles de terapia fisica del RCE: 1 proteccion, 2 en cama, 3 SBC, 4 bipedestacion, 5 marcha. */
export type NivelKtm = 1 | 2 | 3 | 4 | 5;
export type DestinatarioEducacion = "FAMILIA" | "PACIENTE" | "CUIDADOR";

export type ElementoFiltro = "TRACHCARE" | "HEPA";
/** Lo que encontró la ronda en una cama. `elemento` si es un filtro: se resuelve al cambiarlo. */
export interface HallazgoRonda {
  readonly elemento?: "TRACHCARE" | "HEPA" | "HME";
  readonly texto: string;
}

export type FasePveControl = "INICIAL" | "30MIN";
export type MomentoPostExtub = "EXTUB" | "30MIN" | "60MIN" | "120MIN" | "48H";

export type EventoClinico =
  /**
   * Checklist previo a la PVE ("INICIO PVE cumple con 8 criterios" del protocolo de
   * weaning). `criterios` va en el orden de CRITERIOS_PVE; `apto` = los 8 cumplen.
   */
  | (EventoBase & {
      readonly tipo: "EVALUACION_PVE";
      readonly criterios: readonly boolean[];
      readonly apto: boolean;
      /** Hb, PaFi u otro dato que acompana al criterio (texto corto, opcional). */
      readonly datos: string;
      readonly extubacionFueraProtocolo: boolean;
    })
  | (EventoBase & { readonly tipo: "CONTROL_PVE"; readonly fase: FasePveControl; readonly lecturas: LecturasPve })
  | (EventoBase & {
      readonly tipo: "REEVAL_POST_EXTUB";
      readonly momento: MomentoPostExtub;
      readonly fc: Medicion;
      readonly pam: Medicion;
      readonly gcs: Medicion;
      /** Glasgow por componentes: "4-5-6". */
      readonly glasgow?: string;
      readonly fr: Medicion;
      readonly fio2: Medicion;
      readonly spo2: Medicion;
      readonly trabajoResp: string;
      readonly manejoSecreciones: string;
    })
  | (EventoBase & { readonly tipo: "FALLA_POST_EXTUB"; readonly falla: boolean; readonly hipotesis: string; readonly observaciones: string })
  | (EventoBase & { readonly tipo: "INICIO_PVE"; readonly duracionMin: number })
  | (EventoBase & { readonly tipo: "FIN_PVE"; readonly exitosa: boolean })
  /** PVE tolerada y NO se extuba (p. ej. espera de evaluacion de deglucion): cierra la PVE del turno. */
  | (EventoBase & { readonly tipo: "PVE_SIN_EXTUBAR"; readonly motivo: string })
  /**
   * Extubacion planificada. Sin `sinPve` vino despues de una PVE; con `sinPve` fue fuera de
   * protocolo (sin PVE) y el motivo dice por que.
   */
  | (EventoBase & { readonly tipo: "EXTUBACION_PROGRAMADA"; readonly dispositivo: DispositivoPosterior; readonly sinPve?: MotivoExtubacionSinPve })
  /** `accidental`: la extubo el equipo sin querer (no el paciente). Cuenta junto a las autoextubaciones. */
  | (EventoBase & { readonly tipo: "AUTOEXTUBACION"; readonly dispositivo: DispositivoPosterior; readonly accidental?: boolean })
  /** `motivo`: de MOTIVOS_REINTUBACION (la lista del RCE); la hipótesis libre va en el comentario. */
  | (EventoBase & { readonly tipo: "REINTUBACION"; readonly via: "TET" | "TQT"; readonly calibre: string; readonly fijacionCm: string; readonly motivo?: string })
  | (EventoBase & { readonly tipo: "TRAQUEOSTOMIA"; readonly calibre: string; /** 30-nov-2026: tipo de cánula (todas con balón). */ readonly tipoCanula?: string })
  /** Cambio de centimetros a la comisura. NO cuenta como intubacion. */
  | (EventoBase & { readonly tipo: "AJUSTE_TUBO"; readonly fijacionCm: string; readonly motivo: MotivoAjusteTubo })
  /** Recambio del TET por otro: sigue la misma VM, no cuenta como reintubacion. */
  | (EventoBase & { readonly tipo: "CAMBIO_TUBO"; readonly calibre: string; readonly fijacionCm: string; readonly motivo: MotivoCambioVia })
  /** Recambio de la canula de TQT. */
  | (EventoBase & { readonly tipo: "CAMBIO_CANULA"; readonly calibre: string; readonly motivo: MotivoCambioVia; readonly tipoCanula?: string })
  /** Retiro de la TQT: queda con via aerea natural. Accidental si no fue planificada. */
  | (EventoBase & { readonly tipo: "DECANULACION"; readonly dispositivo: Exclude<DispositivoPosterior, "REINTUBACION_INMEDIATA">; readonly accidental: boolean })
  /** No se hizo la PVE en este turno: siempre con razon (las mismas 9 del RCE). No es una extubacion. */
  | (EventoBase & { readonly tipo: "PVE_NO_REALIZADA"; readonly razon: string })
  /**
   * Terapia fisica (KTM) como evento: realizada con su nivel (1 a 5, los del RCE) o no realizada
   * con su motivo. La bipedestacion (nivel 4 o mas) por primera vez en el episodio es el PTO del REM.
   */
  | (EventoBase & {
      readonly tipo: "TERAPIA_FISICA";
      readonly realizada: boolean;
      readonly nivel: NivelKtm | null;
      readonly ems: boolean;
      readonly ims: Medicion;
      readonly motivo: string | null;
      /** 30-nov-2026 (Diego): acceso rápido desde la monitorización, con descripción opcional. */
      readonly estado?: "REALIZADA" | "SUSPENDIDA" | "CONTRAINDICADA";
      readonly borg?: number | null;
      readonly minutos?: number | null;
      readonly asistencia?: string | null;
    })
  /** Entrenamiento muscular inspiratorio: va solo al REM (102501 y terapia respiratoria). */
  | (EventoBase & { readonly tipo: "IMT" })
  /** Educacion al paciente, a la familia o al cuidador (REM 28, B.6 Educacion). */
  | (EventoBase & { readonly tipo: "EDUCACION"; readonly dirigidaA: DestinatarioEducacion })
  /** Adecuación del esfuerzo terapéutico (30-nov-2026, Diego: «AET como evento»). El grupo IIIC deja sin KTM en el RCE. */
  /** Metas del paciente fijadas con el engranaje (30-nov-2026). No es un hecho clínico: no se narra ni cuenta. */
  | (EventoBase & { readonly tipo: "METAS"; readonly metas: import("./metas").MetasPaciente })
  /** Pauta 22 de succión (1-dic-2026): supervisión de un colega aplicando la aspiración con circuito cerrado. Lleva el paciente (RUT) del episodio. No es un hecho clínico. */
  | (EventoBase & { readonly tipo: "SUPERVISION_SUCCION"; readonly supervisado: string; readonly respuestas: readonly boolean[]; readonly cumple: boolean })
  | (EventoBase & { readonly tipo: "AET"; readonly grupo: "I" | "II" | "IIIA" | "IIIB" | "IIIC" })
  | (EventoBase & { readonly tipo: "INICIO_PRONO" })
  | (EventoBase & { readonly tipo: "SUPINACION" })
  | (EventoBase & { readonly tipo: "INICIO_BNM"; readonly farmaco: string })
  | (EventoBase & { readonly tipo: "FIN_BNM" })
  /** Automático al guardar un control (23-nov-2026): el anterior tenía sedantes y este ya no. */
  | (EventoBase & { readonly tipo: "SUSPENSION_SEDACION"; readonly farmacos: readonly string[] })
  /** Igual, con las drogas vasoactivas (vasopresores e inótropos): antes había alguna y ahora ninguna. */
  | (EventoBase & { readonly tipo: "SUSPENSION_DVA"; readonly farmacos: readonly string[] })
  | (EventoBase & {
      readonly tipo: "PCR";
      readonly duracionReanimacionMin: number;
      /** Registro del codigo en vivo: inicio real, si hubo ROSC, choques y la bitacora con hora. */
      readonly realizadaEn?: string;
      readonly rosc?: boolean;
      readonly choques?: number;
      readonly bitacora?: readonly EntradaBitacoraPcr[];
    })
  | (EventoBase & { readonly tipo: "EVENTO_CENTINELA"; readonly descripcion: string })
  /**
   * Evento escrito a mano cuando no está en la lista (Diego, 22-nov-2026): «Electroencefalograma»,
   * «Desplazamiento de cánula»… Queda en la línea de tiempo y en la evolución con su hora; no suma
   * a ninguna cifra. `hora`/`realizadaEn` son la hora en que ocurrió, que puede ser antes de anotarlo.
   */
  | (EventoBase & { readonly tipo: "EVENTO_LIBRE"; readonly descripcion: string; readonly realizadaEn?: string })
  /** Historia clínica del médico (6-dic-2026): ligada al episodio, con autor y fecha. Solo la escribe el perfil médico. */
  | (EventoBase & { readonly tipo: "HISTORIA_MEDICA"; readonly texto: string })
  | (EventoBase & { readonly tipo: "ASISTENCIA_FBC" })
  | (EventoBase & { readonly tipo: "ASISTENCIA_PROCEDIMIENTO"; readonly procedimiento: string })
  | (EventoBase & { readonly tipo: "TOMA_CULTIVO"; readonly muestra: string })
  | (EventoBase & { readonly tipo: "TRASLADO_IMAGEN"; readonly destino: string })
  /** Evaluacion puntual de una escala (MRC-ss, FSS-ICU, PIM/PEF, VISAGE...). Todo nace en blanco. */
  /**
   * Evaluacion puntual. `hora` es la hora REAL en que se hizo (puede ser minutos antes de
   * registrarla); `realizadaEn` es ese momento completo y `registradoEn`, cuando se anoto.
   * `comentario` es la nota clinica de la evaluacion (en la ecografia, el hallazgo).
   */
  | (EventoBase & {
      readonly tipo: "EVALUACION_PUNTUAL";
      readonly escala: IdEscala;
      readonly valores: Readonly<Record<string, number | null>>;
      readonly total: number | null;
      readonly realizadaEn?: string;
    })
  /**
   * `fechaEtiqueta` (23-nov-2026): la fecha que dice la etiqueta, cuando se anota después del cambio
   * (en la ronda). Sin ella, la etiqueta es el día en que se anotó. Manda la ÚLTIMA anotación.
   */
  | (EventoBase & { readonly tipo: "CAMBIO_HMEF"; readonly fechaEtiqueta?: string; /** Vino del RCE (28-nov-2026): no se le devuelve. */ readonly origen?: "RCE" })
  /** Cambio de TrachCare (sonda de circuito cerrado) o filtro HEPA. El HME va como CAMBIO_HMEF. No va atado a un control. */
  | (EventoBase & { readonly tipo: "CAMBIO_FILTRO"; readonly elemento: ElementoFiltro; readonly fechaEtiqueta?: string; readonly origen?: "RCE" })
  /**
   * Ronda de equipos (23-nov-2026): alguien revisó la sala (ventilador y equipos, fechas de filtros).
   * Los hallazgos le aparecen en la campana a quien tiene la cama hasta que se resuelven.
   */
  | (EventoBase & { readonly tipo: "RONDA_EQUIPOS"; readonly hallazgos: readonly HallazgoRonda[]; /** Se respondió elemento por elemento (30-dic-2026): es la que exige el turno noche. La de un toque no la lleva. */ readonly completa?: true })
  /**
   * Coordinación anula un evento mal anotado (25-nov-2026, Diego: «no tengo la capacidad de corregir
   * eventos», la cama 1 con reintubaciones que no ocurrieron). No se borra nada: el evento queda, y esta
   * marca dice quién lo anuló, cuándo y por qué. Un evento anulado deja de contar en todas partes.
   */
  | (EventoBase & { readonly tipo: "ANULACION_EVENTO"; readonly anulaId: Uuid; readonly motivo: string; readonly origen?: "RCE" })
  /**
   * Coordinación corrige la hora de un evento (Diego, 26-nov-2026: «un paciente que se supinó y no se anotó
   * a qué hora»). De solo agregar: el evento original no se toca, esta marca le pone la hora que vale.
   * `origen: "RCE"` = la corrección se hizo en el PC y la trajo el servidor (no se reenvía al RCE).
   */
  | (EventoBase & { readonly tipo: "CORRECCION_EVENTO"; readonly corrigeId: Uuid; readonly en: string; readonly motivo: string; readonly origen?: "RCE" })
  /**
   * Coordinación editó en el PC (8-dic-2026, modo edición sobre la sábana del RCE): anuló o restauró un control o
   * un evento, o corrigió valores de un control. Solo lo crea el servidor a partir del RCE; nunca vuelve al RCE.
   * `valores` usa los nombres del RCE (KAP_FC, VENT_PEEP…): ver core/ajustes-rce.ts. No se borra nada.
   */
  | (EventoBase & {
      readonly tipo: "AJUSTE_RCE";
      readonly objeto: "control" | "evento";
      readonly objetoId: Uuid;
      readonly accion: "ANULA" | "RESTAURA" | "VALORES";
      readonly valores?: Readonly<Record<string, string | number | null>>;
      readonly motivo: string;
      readonly origen: "RCE";
    })
  /** Lo que anota quien RECIBE el turno en la tarjeta de la Entrega (Diego, 26-nov-2026). Sin cifras. */
  | (EventoBase & { readonly tipo: "NOTA_ENTREGA"; readonly texto: string })
  /**
   * Desvinculacion o reconexion del soporte, deducida del modo del control anterior y el
   * nuevo (p. ej. CPAP+PS -> tubo T / HME). `hora` y `realizadaEn` son la hora REAL del
   * cambio, que puede ser antes del control que lo registra.
   */
  | (EventoBase & {
      readonly tipo: "DESVINCULACION" | "RECONEXION";
      readonly desde: Modalidad;
      readonly hasta: Modalidad;
      readonly realizadaEn: string;
    })
  /** Cambio en los equipos de la sala (rastreo de la ubicacion de ventiladores). */
  | (EventoBase & { readonly tipo: "CAMBIO_EQUIPOS"; readonly equipos: readonly EquipoEnSala[]; readonly motivo?: MotivoCambioEquipo })
  /**
   * El paciente cambia de cama. Solo a una cama libre: la que deja necesita aseo terminal.
   * Todo lo demas (dias de VM, PVE, filtros, identidad cifrada) sigue al episodio.
   */
  | (EventoBase & {
      readonly tipo: "TRASLADO_CAMA";
      readonly desde: string;
      readonly hasta: string;
      /** Lo que queda en la cama que se deja (los equipos viven en la cama). */
      readonly equiposDejados?: readonly EquipoEnSala[];
      /** Los equipos de la cama nueva, que pasan a ser los del paciente. */
      readonly equiposNuevos?: readonly EquipoEnSala[];
    });

export type TipoEvento = EventoClinico["tipo"];

/** Eventos que disparan la gestion de riesgo (cap. 7 del plan). */
export const EVENTOS_DE_RIESGO: readonly TipoEvento[] = ["AUTOEXTUBACION", "EVENTO_CENTINELA", "PCR"];

// ---------------------------------------------------------------------------
// APK — Autorizacion de Procedimiento Kinesico
// ---------------------------------------------------------------------------

/** Clave de turno, p. ej. "2026-11-04:DIA". Ver turnos.ts. */
export type TurnoClave = string;

/**
 * Validacion de la pauta APK: una por turno (dos al dia, por profesionales
 * distintos). Lo firmado vale para los controles siguientes del mismo turno.
 *
 * El toque unico registra UNA asercion global atestiguada, no N criterios
 * marcados (docs/PLAN-MAESTRO.md cap. 6). Si un criterio falla, se nombra.
 */
export type MarcaApk = "1" | "0" | "NA";

export interface ValidacionApk {
  readonly id: Uuid;
  readonly episodioId: Uuid;
  readonly turno: TurnoClave;
  /** Fecha local AAAA-MM-DD: va en la celda "Fecha" de la hoja. */
  readonly fecha: string;
  readonly hora: HoraHHMM;
  readonly registradoEn: string;
  readonly rutAutor: string;
  /** Siglas del profesional que ejecuta KTR (ultima fila de la hoja). */
  readonly siglas: string;
  readonly versionPauta: string;
  /** Una marca por fila de CRITERIOS_APK, en el mismo orden que el papel. */
  readonly marcas: readonly MarcaApk[];
  /** NO_CUMPLE si alguna marca es "0". "NA" no cuenta como incumplimiento. */
  readonly resultado: "CUMPLE" | "NO_CUMPLE";
  readonly observacion: string;
}

// ---------------------------------------------------------------------------
// Dotacion
// ---------------------------------------------------------------------------

export type IdTurno = "T1" | "T2" | "T3" | "T4" | "SUBROGANCIA" | "REEMPLAZO";

/**
 * Profesional de la dotacion. Su identificador es el CORREO (en minusculas): es lo que va en
 * `rutAutor` y `rutTitular` (nombres historicos de esos campos). El RUT del profesional no
 * existe en la app. La lista real vive en la hoja «usuarios» de Google.
 */
export interface Profesional {
  readonly correo: string;
  readonly nombre: string;
  readonly turno: IdTurno;
  /** INTERNO: estudiante en practica (Diego, 19-nov-2026). Firma como «Int.», no como «Klgo.». */
  /** MEDICO (24-nov-2026): médico de la UCI, solo lectura (sábana, signos vitales y Entrega). */
  /** SUPERVISION (7-dic-2026): Enfermería (Jefatura / Subrogancia). Solo aplica pautas IAAS; no registra nada clínico. */
  readonly rol: "KINE_CLINICO" | "COORDINACION" | "INTERNO" | "MEDICO" | "SUPERVISION" | "TENS";
  /** Ve el Museo mientras esta en prueba (columna «museo» de la hoja «usuarios»). */
  readonly museo?: boolean;
  /** Ve las 2 camas de prueba del RCE (columna «tester», 28-nov-2026: Álvaro). Lo que haga ahí también llega al RCE. */
  readonly tester?: boolean;
  /** Ve la 🛡️ Auditoría (columna «admin», 9-dic-2026: Diego y Manuel). El servidor lo vuelve a exigir. */
  readonly admin?: boolean;
}
