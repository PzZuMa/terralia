import {
  actualizarActa,
  borrarActa,
  crearActa,
  listarActas,
} from "@/api/oficina";
import type { Acta, EntradaActa } from "@/types/oficina";

import { useExpedientes } from "./useExpedientes";
import {
  VistaOficina,
  type CampoFormulario,
  type Columna,
} from "./VistaOficina";

const TIPOS = ["replanteo", "seguridad", "seguimiento", "entrega", "otra"];

export default function Actas() {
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
      etiqueta: "Tipo",
      tipo: "select",
      opciones: TIPOS.map((tipo) => ({ valor: tipo, etiqueta: tipo })),
    },
    { k: "participantes", etiqueta: "Participantes" },
    { k: "resumen", etiqueta: "Resumen", tipo: "textarea", obligatorio: true },
  ];

  const columnas: Array<Columna<Acta>> = [
    { clave: "fecha", etiqueta: "Fecha" },
    { clave: "tipo", etiqueta: "Tipo" },
    { clave: "resumen", etiqueta: "Resumen" },
    { clave: "participantes", etiqueta: "Participantes" },
    {
      clave: "expedienteId",
      etiqueta: "Expediente",
      render: (acta) => etiqueta(acta.expedienteId),
    },
  ];

  return (
    <VistaOficina<Acta>
      titulo="Actas"
      descripcion="Actas de replanteo, seguridad, seguimiento y entrega de la obra."
      clave="actas"
      etiquetaNuevo="Nueva acta"
      listar={listarActas}
      crear={(item) => crearActa(item as unknown as EntradaActa)}
      actualizar={(id, item) =>
        actualizarActa(id, item as unknown as Partial<EntradaActa>)
      }
      borrar={borrarActa}
      campos={campos}
      columnas={columnas}
      aValores={(acta) => ({
        fecha: acta.fecha,
        expedienteId: acta.expedienteId,
        tipo: acta.tipo ?? "",
        participantes: acta.participantes ?? "",
        resumen: acta.resumen,
      })}
      etiquetaBorrado={(acta) => `${acta.fecha} · ${acta.resumen}`}
    />
  );
}
