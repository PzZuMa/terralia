/** Contrato de cliente del sidecar BCF y del visor 3D (EX-12). */

export interface EstadoBcf {
  status?: string;
  app?: string;
  topics?: number;
  [clave: string]: unknown;
}

export interface ModeloBcf {
  model_id: string;
  schema?: string;
  element_count?: number;
  name?: string;
  nombre?: string;
  version?: number;
  project_name?: string;
  [clave: string]: unknown;
}

export interface ItemMedicionIfc {
  etiqueta: string;
  cantidad: number;
  unidad: string;
  guid: string | null;
  origen: string;
  ref: string;
  precio: number;
}

export interface MedicionesIfc {
  ok: boolean;
  model_id: string;
  unit_scale: number;
  items: ItemMedicionIfc[];
  saltadas: number;
}

export interface ElementoGeometriaBcf {
  ifc_class: string;
  name?: string;
  guid?: string;
  verts: number[];
  idx: number[];
}

export interface GeometriaBcf {
  model_id: string;
  schema: string;
  elementos: number;
  triangulos: number;
  elements: ElementoGeometriaBcf[];
}

export interface TopicBcf {
  guid: string;
  title?: string;
  topic_status?: string;
  topic_type?: string;
  [clave: string]: unknown;
}

export interface ComentarioBcf {
  guid: string;
  author?: string;
  comment?: string;
  [clave: string]: unknown;
}
