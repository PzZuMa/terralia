/** Contrato del copiloto de skills (EX-17). */

export interface EntradaSkill {
  etiqueta: string;
  ph?: string | null;
  req?: boolean;
}

export interface SkillPublica {
  id: string;
  nombre: string;
  desc: string;
  ref: string | null;
  refObligatoria: boolean;
  entrada: EntradaSkill | null;
  salida: "texto" | "propuesta";
  col: string | null;
}

export interface CatalogoIA {
  ok: boolean;
  llm: boolean;
  proveedor: string | null;
  modelo: string | null;
  vista: string | null;
  skills: Record<string, SkillPublica[]>;
}

export interface PeticionSkill {
  vista: string;
  skill: string;
  entrada?: string;
  refId?: string;
  proyectoId?: string;
}

/** Propuesta ya saneada por el servidor (sin importes ni campos libres). */
export interface PropuestaIA {
  [clave: string]: unknown;
}

export interface ResultadoSkill {
  ok: boolean;
  vista: string;
  skill: string;
  nombre: string;
  salida: "texto" | "propuesta";
  col: string | null;
  hechos: string[];
  fecha: string;
  llm: boolean;
  modelo: string | null;
  texto: string | null;
  propuesta: PropuestaIA[];
  descartados: number;
  aviso: string | null;
}

export interface FuncionUsoIA {
  clave: string;
  nombre: string;
  datos: string;
  claves: string;
  eventos: number;
  delAsiento: number;
  llm: number;
  propuestas: number;
  errores: number;
  disponible?: boolean;
}

export interface RespuestaUsoIA {
  ok: boolean;
  funciones: FuncionUsoIA[];
  doctrina: string;
}

/** Contrato de la automedición por visión (EX-18). */
export interface ElementoAutomedir {
  tipo: "area" | "longitud" | "recuento";
  etiqueta: string;
  poligono: [number, number][];
  confianza: number | null;
}

export interface ResultadoAutomedir {
  ok: boolean;
  elementos: ElementoAutomedir[];
  descartados: number;
  modelo: string;
  proveedor: string;
  aviso: string | null;
}

export interface EstadoAutomedir {
  ok: boolean;
  configurada: boolean;
  proveedor: string | null;
  modelo: string | null;
  limiteBytes: number;
  tipos: string[];
}
