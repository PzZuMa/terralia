import {
  actualizarPeritacion,
  borrarPeritacion,
  crearPeritacion,
  listarPeritaciones,
} from "@/api/oficina";
import type { EntradaPeritacion, Peritacion } from "@/types/oficina";
import { CeldaTexto } from "@/components/CeldaTexto";

import { useExpedientes } from "./useExpedientes";
import {
  VistaOficina,
  type CampoFormulario,
  type Columna,
} from "./VistaOficina";

const TIPOS = ["patología", "dictamen", "informe pericial", "valoración"];
const ESTADOS = ["borrador", "revisión", "emitido", "judicial"];

export default function Peritaciones() {
  const { opciones, etiqueta } = useExpedientes();

  const campos: CampoFormulario[] = [
    { k: "fecha", etiqueta: "Fecha", tipo: "date", obligatorio: true },
    {
      k: "tipo",
      etiqueta: "Tipo",
      tipo: "select",
      opciones: TIPOS.map((tipo) => ({ valor: tipo, etiqueta: tipo })),
    },
    { k: "cliente", etiqueta: "Cliente" },
    {
      k: "expedienteId",
      etiqueta: "Expediente",
      tipo: "select",
      opciones,
    },
    { k: "elemento", etiqueta: "Elemento constructivo afectado" },
    { k: "hipotesis", etiqueta: "Hipótesis de partida", tipo: "textarea" },
    { k: "hallazgos", etiqueta: "Hallazgos", tipo: "textarea" },
    { k: "causa", etiqueta: "Causa probable", tipo: "textarea" },
    {
      k: "estado",
      etiqueta: "Estado",
      tipo: "select",
      opciones: ESTADOS.map((estado) => ({ valor: estado, etiqueta: estado })),
    },
  ];

  const columnas: Array<Columna<Peritacion>> = [
    { clave: "fecha", etiqueta: "Fecha" },
    { clave: "tipo", etiqueta: "Tipo" },
    { clave: "cliente", etiqueta: "Cliente" },
    { clave: "elemento", etiqueta: "Elemento" },
    { clave: "estado", etiqueta: "Estado" },
    {
      clave: "hipotesis",
      etiqueta: "Hipótesis",
      render: (peritacion) => <CeldaTexto valor={peritacion.hipotesis} />,
    },
    {
      clave: "hallazgos",
      etiqueta: "Hallazgos",
      render: (peritacion) => <CeldaTexto valor={peritacion.hallazgos} />,
    },
    {
      clave: "causa",
      etiqueta: "Causa",
      render: (peritacion) => <CeldaTexto valor={peritacion.causa} />,
    },
    {
      clave: "expedienteId",
      etiqueta: "Expediente",
      render: (peritacion) => etiqueta(peritacion.expedienteId),
    },
  ];

  return (
    <VistaOficina<Peritacion>
      titulo="Peritaciones"
      descripcion="Dictámenes y peritaciones: hipótesis, hallazgos y causa probable."
      clave="peritaciones"
      etiquetaNuevo="Nueva peritación"
      listar={listarPeritaciones}
      crear={(item) => crearPeritacion(item as unknown as EntradaPeritacion)}
      actualizar={(id, item) =>
        actualizarPeritacion(id, item as unknown as Partial<EntradaPeritacion>)
      }
      borrar={borrarPeritacion}
      campos={campos}
      columnas={columnas}
      aValores={(peritacion) => ({
        fecha: peritacion.fecha,
        tipo: peritacion.tipo ?? "",
        cliente: peritacion.cliente ?? "",
        expedienteId: peritacion.expedienteId ?? "",
        elemento: peritacion.elemento ?? "",
        hipotesis: peritacion.hipotesis ?? "",
        hallazgos: peritacion.hallazgos ?? "",
        causa: peritacion.causa ?? "",
        estado: peritacion.estado ?? "",
      })}
      etiquetaBorrado={(peritacion) =>
        [peritacion.fecha, peritacion.cliente ?? peritacion.elemento ?? ""]
          .filter(Boolean)
          .join(" · ")
      }
    />
  );
}
