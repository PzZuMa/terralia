export interface Punto {
  x: number;
  y: number;
}

export type TipoMedicion = "longitud" | "area" | "recuento" | "ifc" | "bc3";

export type Herramienta =
  | "sel"
  | "lon"
  | "area"
  | "rect"
  | "recuento"
  | "calibrar"
  | "pan";

export interface Plano {
  id: string;
  archivo: string;
  tipo: string;
  original: string | null;
  bytes: number;
}

export interface Medicion {
  id: string;
  tipo: TipoMedicion;
  etiqueta: string;
  puntos: Punto[];
  precio: number;
  desperdicio: number;
  origen: string;
  /** Referencia estable de importación DXF/FreeCAD (idempotencia). */
  ref?: string | null;
  confianza: number | null;
  creadoEn: string;
  pagina: number;
  /** Calculados en servidor; el cliente nunca los recalcula. */
  valor: number;
  unidad: string;
  cantidad?: number | null;
  /** Capítulo de presupuesto (EX-17); null = sin capítulo. */
  capitulo?: string | null;
  /** Solo en el cliente: ítem aún no confirmado por el servidor. */
  _local?: boolean;
  /** Solo en el cliente: recuento al que se siguen añadiendo puntos. */
  _recuentoActivo?: boolean;
}

export interface Proyecto {
  id: string;
  nombre: string;
  escala: number | null;
  sistema: "m" | "ft";
  pagina: number;
  zona: string;
  plano: Plano | null;
  items: Medicion[];
  comprobaciones: unknown[];
  conversacion: unknown[];
  coordinaciones: unknown[];
  creadoEn: string;
  actualizadoEn: string;
}

export interface ProyectoResumen {
  id: string;
  nombre: string;
  actualizadoEn: string;
  numItems: number;
  plano: Plano | null;
}

export interface AccionSugerida {
  calibrar?: number;
  etiqueta?: string;
  completar?: Punto[];
}

export interface Sugerencia {
  tipo: "aviso" | "escala" | "habitacion" | "paralelo" | string;
  texto: string;
  accion: AccionSugerida | null;
}

export interface RespuestaPlanoSubido {
  ok: boolean;
  archivo: string;
  bytes: number;
  tipo: string;
}

export interface RespuestaGuardado {
  ok: boolean;
  actualizadoEn: string;
  items: Medicion[];
}

// ---------------------------------------------------------------------------
// CAD: DXF y FreeCAD (EX-11)
// ---------------------------------------------------------------------------

export interface UnidadesDxf {
  insunits: number;
  nombre: string | null;
  metrosPorUnidad: number | null;
  origen: string;
}

export interface TrazoDxf {
  c: number;
  p: number[];
  z: number;
}

export interface TextoDxf {
  c: number;
  x: number;
  y: number;
  h: number;
  r: number;
  s: string;
}

export interface RecintoDxf {
  id: string;
  capa: number;
  puntos: [number, number][];
  area: number;
  perimetro: number;
  areaM2: number | null;
  perimetroM: number | null;
  etiqueta: string | null;
}

export interface BloqueDxf {
  capa: number;
  nombre: string;
  n: number;
  puntos: [number, number][];
}

export interface CapaDxf {
  nombre: string;
  color: string;
  entidades: number;
  recintos: number;
  areaRecintos: number;
  longitudAbierta: number;
  longitudAbiertaM: number | null;
  textos: number;
}

export interface ResumenDxf {
  capas: number;
  trazos: number;
  vertices: number;
  textos: number;
  recintos: number;
  bloques: number;
  cotas: number;
  auditoria: number;
}

export interface GeometriaDxf {
  ok: boolean;
  version: number;
  unidades: UnidadesDxf;
  extents: { minX: number; minY: number; maxX: number; maxY: number };
  capas: CapaDxf[];
  geometria: TrazoDxf[];
  textos: TextoDxf[];
  recintos: RecintoDxf[];
  bloques: BloqueDxf[];
  resumen: ResumenDxf;
  avisos: string[];
  motor: string;
}

export interface RespuestaDxf {
  ok: boolean;
  archivo: string;
  unidades: UnidadesDxf;
  resumen: ResumenDxf;
  avisos: string[];
}

/** Partida importada de DXF, FreeCAD o QTO IFC para añadir a Mediciones. */
export interface PartidaImportada {
  etiqueta: string;
  cantidad: number;
  unidad: string;
  ref: string;
  origen?: string;
}

export interface EstadoDxf {
  ok: boolean;
  ezdxf: string | null;
  error: string | null;
  dwg: boolean;
}

export interface EstadoFreecad {
  disponible: boolean;
  motor: string;
}

export interface EstadoCad {
  ok: boolean;
  dxf: EstadoDxf;
  freecad: EstadoFreecad;
}

export interface LosaInforme {
  id: string;
  etiqueta: string;
  area_m2: number;
  volumen_m3: number;
}

export interface InformeFreecad {
  ok: boolean;
  muros: number;
  segmentos: number;
  ml_muros: number;
  losas: number;
  m2_losas: number;
  marcadores: number;
  sin_geometria: number;
  volumen_muros_m3: number;
  losas_detalle: LosaInforme[];
  parametros: {
    grosor_muro_m: number;
    altura_muro_m: number;
    canto_losa_m: number;
  };
  avisos: string[];
  error?: string;
}

export interface ModeloFreecad {
  ok: boolean;
  id: string;
  informe: InformeFreecad;
}

export interface ParametrosFreecad {
  grosorMuro: number;
  alturaMuro: number;
  cantoLosa: number;
}

export interface SeleccionImportacion {
  recintos: number[];
  longitudes: number[];
  bloques: number[];
}
