import {
  actualizarCertificacion,
  borrarCertificacion,
  crearCertificacion,
  listarCertificaciones,
  obtenerHechos,
} from "@/api/oficina";
import type { Certificacion, EntradaCertificacion } from "@/types/oficina";
import { useQuery } from "@tanstack/react-query";
import { CeldaTexto } from "@/components/CeldaTexto";

import { PanelHechosCertificaciones } from "./PanelHechos";
import { useExpedientes } from "./useExpedientes";
import {
  VistaOficina,
  type CampoFormulario,
  type Columna,
} from "./VistaOficina";

const ESTADOS = ["borrador", "emitida", "cobrada", "anulada"];

const eur = new Intl.NumberFormat("es-ES", {
  style: "currency",
  currency: "EUR",
});

export default function Certificaciones() {
  const { opciones, etiqueta } = useExpedientes();
  const hechos = useQuery({
    queryKey: ["oficina", "hechos"],
    queryFn: obtenerHechos,
    staleTime: 30_000,
  });
  const pendientes = new Map(
    (hechos.data?.certificaciones.pendientes ?? []).map((fila) => [fila.id, fila]),
  );

  const campos: CampoFormulario[] = [
    { k: "numero", etiqueta: "Nº certificación", obligatorio: true },
    { k: "fecha", etiqueta: "Fecha", tipo: "date", obligatorio: true },
    {
      k: "expedienteId",
      etiqueta: "Expediente",
      tipo: "select",
      obligatorio: true,
      opciones,
    },
    {
      k: "importe",
      etiqueta: "Importe (€)",
      tipo: "number",
      paso: "0.01",
      placeholder: "0.00",
    },
    {
      k: "estado",
      etiqueta: "Estado",
      tipo: "select",
      opciones: ESTADOS.map((estado) => ({ valor: estado, etiqueta: estado })),
    },
    { k: "concepto", etiqueta: "Concepto", tipo: "textarea" },
  ];

  const columnas: Array<Columna<Certificacion>> = [
    { clave: "numero", etiqueta: "Nº" },
    { clave: "fecha", etiqueta: "Fecha" },
    {
      clave: "expedienteId",
      etiqueta: "Expediente",
      render: (certificacion) => etiqueta(certificacion.expedienteId),
    },
    {
      clave: "importe",
      etiqueta: "Importe",
      render: (certificacion) =>
        certificacion.importe === null ? "—" : eur.format(certificacion.importe),
    },
    { clave: "estado", etiqueta: "Estado" },
    {
      clave: "concepto",
      etiqueta: "Concepto",
      render: (certificacion) => <CeldaTexto valor={certificacion.concepto} />,
    },
    {
      clave: "fechaEmision",
      etiqueta: "Emisión",
      render: (certificacion) => certificacion.fechaEmision ?? "—",
    },
    {
      clave: "fechaCobro",
      etiqueta: "Cobro",
      render: (certificacion) => certificacion.fechaCobro ?? "—",
    },
    {
      clave: "antiguedad",
      etiqueta: "Antigüedad",
      render: (certificacion) => {
        const hecho = pendientes.get(certificacion.id);
        return hecho
          ? `${hecho.tramo} · ${hecho.diasEmitida} días`
          : "—";
      },
    },
  ];

  return (
    <VistaOficina<Certificacion>
      titulo="Certificaciones"
      descripcion="Certificaciones de obra: importes, estados y antigüedad de cobro calculada en servidor."
      clave="certificaciones"
      etiquetaNuevo="Nueva certificación"
      listar={listarCertificaciones}
      crear={(item) => crearCertificacion(item as unknown as EntradaCertificacion)}
      actualizar={(id, item) =>
        actualizarCertificacion(
          id,
          item as unknown as Partial<EntradaCertificacion>,
        )
      }
      borrar={borrarCertificacion}
      campos={campos}
      columnas={columnas}
      aValores={(certificacion) => ({
        numero: certificacion.numero,
        fecha: certificacion.fecha,
        expedienteId: certificacion.expedienteId,
        importe:
          certificacion.importe === null ? "" : String(certificacion.importe),
        estado: certificacion.estado ?? "",
        concepto: certificacion.concepto ?? "",
      })}
      etiquetaBorrado={(certificacion) =>
        `${certificacion.numero} · ${certificacion.fecha}`
      }
    >
      <PanelHechosCertificaciones />
    </VistaOficina>
  );
}
