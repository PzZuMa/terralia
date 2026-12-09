/**
 * Tipos de Economía (EX-13).
 *
 * El documento del plan es abierto (JSONB) y el servidor devuelve además un
 * bloque `calculado` con todas las cifras ya hechas. El navegador solo
 * formatea: no replica ninguna fórmula económica.
 */

export interface EquipoFila {
  id?: string;
  nombre?: string;
  rol?: string;
  categoria: "socio" | "colaborador" | "admin" | string;
  brutoAnual: number;
  bonificacion: number;
  horasAnio: number;
  [clave: string]: unknown;
}

export interface VentaFila {
  linea: string;
  nombre: string;
  contratado: number;
  enGestion: number;
  pctExito: number;
  colabEstructuras: number;
  colabInstalaciones: number;
  colabMediciones: number;
  colabOtros: number;
  [clave: string]: unknown;
}

export interface CuentaPresupuesto {
  grupo: string;
  cuenta: string;
  concepto: string;
  importe: number;
  [clave: string]: unknown;
}

export interface FilaTesoreria {
  nombre: string;
  meses: number[];
  [clave: string]: unknown;
}

export interface LineaHonorarios {
  rol: string;
  semanas?: number | null;
  diasSemana: number;
  horasDia: number;
  costeHora: number;
  [clave: string]: unknown;
}

export interface FaseHonorarios {
  nombre: string;
  semanas: number;
  lineas: LineaHonorarios[];
  [clave: string]: unknown;
}

export interface DocumentoEconomia {
  anyo: number;
  reglas: { ssPct: number; fraccionDGSocios: number };
  equipo: EquipoFila[];
  ventas: VentaFila[];
  presupuesto: CuentaPresupuesto[];
  tesoreria: { gastos: FilaTesoreria[]; ingresos: FilaTesoreria[] };
  honorarios: {
    porcentajes: { cd: number; ce: number; bb: number };
    fases: FaseHonorarios[];
  };
  propuesta: {
    exclusiones: string;
    formaPago: string;
    validez: string;
    observaciones: string;
  };
  [clave: string]: unknown;
}

export interface EquipoCalculado {
  costeSocios: number;
  costeColab: number;
  costeAdmin: number;
  costesDirectos: number;
  horasDirectas: number;
  costeHoraDirecto: number | null;
  socios: Array<{ horas: number; coste: number }>;
  filas: Array<{
    ss: number;
    coste: number;
    horas: number;
    costeHora: number;
    [clave: string]: unknown;
  }>;
  [clave: string]: unknown;
}

export interface VentasCalculadas {
  contratado: number;
  ponderado: number;
  total: number;
  gastos: number;
  neto: number;
  filas: Array<{ ponderado: number; total: number; gastos: number; neto: number }>;
}

export interface PresupuestoCalculado {
  A: number;
  B: number;
  C: number;
  D: number;
  E: number;
  pctB: number;
  pctD: number;
  pctC: number;
  pctE: number;
}

export interface MesTesoreria {
  i: number;
  mes: string;
  gas: number;
  ing: number;
  beneficio: number;
  acumulado: number;
}

export interface TesoreriaCalculada {
  meses: MesTesoreria[];
  totalGastos: number;
  totalIngresos: number;
  minimo: number;
  rojos: number;
}

export interface FaseCalculada {
  nombre: string;
  semanas: number;
  horas: number;
  coste: number;
  lineas: Array<{
    rol: string;
    semanas: number;
    diasSemana: number;
    horasDia: number;
    costeHora: number;
    horas: number;
    coste: number;
  }>;
}

export interface HonorariosCalculados {
  fases: FaseCalculada[];
  horasTotales: number;
  cd: number;
  h: number;
  ceE: number;
  bbE: number;
  costeHoraMedio: number;
  suelo: number;
  colchon: number;
  avisos: string[];
}

export interface FilaCronograma {
  nombre: string;
  semanas: number;
  inicioSem: number;
  semanaInicio: number;
  semanaFin: number;
  inicio: string;
  fin: string;
  pctInicio: number;
  pctAncho: number;
}

export interface CronogramaCalculado {
  inicio: string;
  filas: FilaCronograma[];
  totalSemanas: number;
  meses: number;
  aviso: string | null;
}

export interface KpisCalculados {
  horasDirectas: number;
  horasTotales: number;
  costeHoraDirecto: number | null;
  planIngresos: number;
  planEstructura: number;
  estructuraPct: number | null;
  margenPct: number | null;
  reales: number;
  gastosReales: number;
  tesoreriaRojos: number;
  tesoreriaMinimo: number;
  ingresoPorHoraDirecta: number;
}

export interface CalculadoEconomia {
  equipo: EquipoCalculado;
  ventas: VentasCalculadas;
  presupuesto: PresupuestoCalculado;
  tesoreria: TesoreriaCalculada;
  honorarios: HonorariosCalculados;
  cronograma: CronogramaCalculado;
  kpis: KpisCalculados;
}

export interface RespuestaEconomia {
  ok: boolean;
  economia: DocumentoEconomia;
  sembrado: boolean;
  calculado: CalculadoEconomia;
  meta: {
    creadoPorId: string | null;
    creadoPor: string | null;
    creadoEn: string;
    actualizadoPorId: string | null;
    actualizadoPor: string | null;
    actualizadoEn: string;
  } | null;
}

export interface PorcentajesHonorarios {
  cd: number;
  ce: number;
  bb: number;
}

export interface CalculoHonorariosEntrada {
  porcentajes: PorcentajesHonorarios;
  fases: FaseHonorarios[];
}

export interface ResumenHonorarios {
  horasTotales: number;
  costeDirecto: number;
  honorarios: number;
  costeEstructural: number;
  beneficioBruto: number;
  costeHoraMedio: number;
  sueloNegociacion: number;
  horasColchon: number;
}

export interface RespuestaHonorarios {
  ok: boolean;
  fases: FaseCalculada[];
  resumen: ResumenHonorarios;
  avisos: string[];
}

export type EstadoPropuesta =
  | "borrador"
  | "presentada"
  | "aceptada"
  | "rechazada";

export interface PropuestaHonorarios {
  id: string;
  creadoPorId?: string | null;
  creadoPor?: string | null;
  actualizadoPorId?: string | null;
  actualizadoPor?: string | null;
  titulo: string;
  horas: number;
  costeDirecto: number;
  honorarios: number;
  costeEstructural: number;
  beneficioBruto: number;
  sueloNegociacion: number;
  estado: EstadoPropuesta;
  creadoEn: string;
  actualizadoEn: string;
}

export interface EntradaPropuesta {
  titulo: string;
  horas?: number;
  costeDirecto?: number;
  honorarios?: number;
  costeEstructural?: number;
  beneficioBruto?: number;
  sueloNegociacion?: number;
  estado?: EstadoPropuesta;
}

export interface PoliticaPrecio {
  t: string;
  aprobadaPor: string;
  metodoCosteHora: {
    ssPct: number;
    fraccionDGSocios: number;
    preset: string | null;
  };
  ce: number;
  bb: number;
  sueloHora: number | null;
  minimoHora: number | null;
  cuentaResultados: {
    costeHoraDirecto: number | null;
    costesDirectos: number;
    horasDirectas: number;
    costeAdmin: number;
    desglose: Array<{
      nombre: string | null;
      categoria: string | null;
      coste: number;
      horas: number;
      costeHora: number;
    }>;
  };
  aviso?: string;
}

export interface RespuestaPoliticaPrecio {
  ok: boolean;
  politicaPrecio: PoliticaPrecio | null;
  aviso?: string;
}

export interface PanelPrecio {
  ok: boolean;
  horaCobrada: number | null;
  sueloHora: number | null;
  minimoHora: number | null;
  semaforo: "verde" | "ámbar" | "rojo" | null;
  cargasSocio: Record<string, { directas: number; estructurales: number }>;
  costeAdministracion: number | null;
  horasMedicion: number;
  concentracion: Array<{
    cliente: string;
    importe: number;
    pct: number | null;
  }>;
  alertaConcentracion: Array<{
    cliente: string;
    importe: number;
    pct: number | null;
  }>;
  dso: number | null;
  provisionImpagos: number;
  costeLicitacion: Array<{
    titulo: string | null;
    horasEstimadas: number;
    coste: number | null;
    importe: number;
    compensa: boolean;
  }>;
  planVsReal: Array<{
    partida: string | null;
    previsto: number;
    real: number;
    desviacion: number | null;
  }>;
  previstasVsConsumidas: Record<
    string,
    {
      previstas: number | null;
      consumidas: number;
      desviacionPct: number | null;
      aviso: string | null;
    }
  >;
  calculadoEn: string;
}
