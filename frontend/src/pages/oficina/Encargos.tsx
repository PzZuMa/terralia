import {
  actualizarEncargo,
  borrarEncargo,
  crearEncargo,
  listarEncargos,
} from "@/api/oficina";
import type { Encargo, EntradaEncargo } from "@/types/oficina";
import { CeldaTexto } from "@/components/CeldaTexto";

import {
  VistaOficina,
  type CampoFormulario,
  type Columna,
  type Opcion,
} from "./VistaOficina";

const TIPOS = [
  "encargo directo",
  "concurso",
  "propuesta comercial",
  "licitación",
];

const ESTADOS = [
  "lead",
  "propuesta presentada",
  "ganado",
  "perdido",
  "descartado",
];

function opciones(valores: string[]): Opcion[] {
  return valores.map((valor) => ({ valor, etiqueta: valor }));
}

function euros(valor: number | null): string {
  if (valor === null) {
    return "—";
  }
  return new Intl.NumberFormat("es-ES", {
    style: "currency",
    currency: "EUR",
  }).format(valor);
}

const CAMPOS: CampoFormulario[] = [
  { k: "titulo", etiqueta: "Encargo / concurso", obligatorio: true },
  { k: "cliente", etiqueta: "Cliente / convocante" },
  { k: "tipo", etiqueta: "Tipo", tipo: "select", opciones: opciones(TIPOS) },
  {
    k: "importe",
    etiqueta: "Honorarios propuestos (€)",
    tipo: "number",
    paso: "0.01",
  },
  {
    k: "probabilidad",
    etiqueta: "Probabilidad (%)",
    tipo: "number",
    paso: "1",
    minimo: 0,
    maximo: 100,
    placeholder: "0-100",
  },
  { k: "fecha", etiqueta: "Fecha", tipo: "date" },
  { k: "estado", etiqueta: "Estado", tipo: "select", opciones: opciones(ESTADOS) },
  {
    k: "horasEstimadas",
    etiqueta: "Horas estimadas",
    tipo: "number",
    paso: "0.01",
  },
  { k: "notas", etiqueta: "Notas", tipo: "textarea" },
];

const COLUMNAS: Array<Columna<Encargo>> = [
  { clave: "titulo", etiqueta: "Encargo / concurso" },
  { clave: "cliente", etiqueta: "Cliente / convocante" },
  { clave: "tipo", etiqueta: "Tipo" },
  { clave: "importe", etiqueta: "Importe", render: (encargo) => euros(encargo.importe) },
  {
    clave: "probabilidad",
    etiqueta: "Probabilidad",
    render: (encargo) =>
      encargo.probabilidad === null ? "—" : `${encargo.probabilidad}%`,
  },
  { clave: "fecha", etiqueta: "Fecha" },
  { clave: "estado", etiqueta: "Estado" },
  {
    clave: "horasEstimadas",
    etiqueta: "Horas est.",
    render: (encargo) =>
      encargo.horasEstimadas === null ? "—" : `${encargo.horasEstimadas} h`,
  },
  {
    clave: "notas",
    etiqueta: "Notas",
    render: (encargo) => <CeldaTexto valor={encargo.notas} />,
  },
];

function aValores(encargo: Encargo): Record<string, string> {
  return {
    titulo: encargo.titulo,
    cliente: encargo.cliente ?? "",
    tipo: encargo.tipo ?? "",
    importe: encargo.importe === null ? "" : String(encargo.importe),
    probabilidad:
      encargo.probabilidad === null ? "" : String(encargo.probabilidad),
    fecha: encargo.fecha ?? "",
    estado: encargo.estado ?? "",
    horasEstimadas:
      encargo.horasEstimadas === null ? "" : String(encargo.horasEstimadas),
    notas: encargo.notas ?? "",
  };
}

export default function Encargos() {
  return (
    <VistaOficina<Encargo>
      titulo="Encargos"
      descripcion="Leads, concursos y propuestas comerciales: lo que no se persigue, no llega."
      clave="encargos"
      etiquetaNuevo="Nuevo encargo"
      listar={listarEncargos}
      crear={(item) => crearEncargo(item as unknown as EntradaEncargo)}
      actualizar={(id, item) =>
        actualizarEncargo(id, item as unknown as Partial<EntradaEncargo>)
      }
      borrar={borrarEncargo}
      campos={CAMPOS}
      columnas={COLUMNAS}
      aValores={aValores}
      etiquetaBorrado={(encargo) => encargo.titulo}
    />
  );
}
