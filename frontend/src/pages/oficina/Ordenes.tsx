import {
  actualizarOrden,
  borrarOrden,
  crearOrden,
  listarOrdenes,
} from "@/api/oficina";
import type { EntradaOrden, Orden } from "@/types/oficina";

import { useExpedientes } from "./useExpedientes";
import {
  VistaOficina,
  type CampoFormulario,
  type Columna,
} from "./VistaOficina";

const TIPOS = [
  "replanteo",
  "inicio de obra",
  "seguimiento",
  "suspensión",
  "reanudación",
  "obra terminada",
  "visado",
  "otra",
];

export default function Ordenes() {
  const { opciones, etiqueta } = useExpedientes();

  const campos: CampoFormulario[] = [
    { k: "fecha", etiqueta: "Fecha", tipo: "date", obligatorio: true },
    {
      k: "expedienteId",
      etiqueta: "Expediente",
      tipo: "select",
      obligatorio: true,
      opciones,
    },
    {
      k: "tipo",
      etiqueta: "Tipo de orden",
      tipo: "select",
      opciones: TIPOS.map((tipo) => ({ valor: tipo, etiqueta: tipo })),
    },
    { k: "descripcion", etiqueta: "Descripción", tipo: "textarea", obligatorio: true },
  ];

  const columnas: Array<Columna<Orden>> = [
    { clave: "fecha", etiqueta: "Fecha" },
    { clave: "tipo", etiqueta: "Tipo" },
    { clave: "descripcion", etiqueta: "Descripción" },
    {
      clave: "expedienteId",
      etiqueta: "Expediente",
      render: (orden) => etiqueta(orden.expedienteId),
    },
  ];

  return (
    <VistaOficina<Orden>
      titulo="Órdenes DF"
      descripcion="Órdenes de dirección facultativa: replanteos, visitas, suspensiones y entregas."
      clave="ordenes"
      etiquetaNuevo="Nueva orden"
      listar={listarOrdenes}
      crear={(item) => crearOrden(item as unknown as EntradaOrden)}
      actualizar={(id, item) =>
        actualizarOrden(id, item as unknown as Partial<EntradaOrden>)
      }
      borrar={borrarOrden}
      campos={campos}
      columnas={columnas}
      aValores={(orden) => ({
        fecha: orden.fecha,
        expedienteId: orden.expedienteId,
        tipo: orden.tipo ?? "",
        descripcion: orden.descripcion,
      })}
      etiquetaBorrado={(orden) => `${orden.fecha} · ${orden.descripcion}`}
    />
  );
}
