/** Informe IFC de solo lectura (EX-12). */

export interface ElementoIfc {
  clase: string;
  nombre: string;
  guid: string;
  cantidad: number | null;
  unidad: string | null;
  medida: string | null;
}

export interface ResumenIfc {
  total: number;
  conCantidad: number;
}

export interface InformeIfc {
  ok: boolean;
  elementos: ElementoIfc[];
  resumen: ResumenIfc;
  aviso: string | null;
}
