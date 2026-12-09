import {
  actualizarLicencia,
  borrarLicencia,
  crearLicencia,
  listarLicencias,
  obtenerHechos,
} from "@/api/oficina";
import type { EntradaLicencia, Licencia } from "@/types/oficina";
import { useQuery } from "@tanstack/react-query";
import { CeldaTexto } from "@/components/CeldaTexto";

import { PanelHechosLicencias } from "./PanelHechos";
import { useExpedientes } from "./useExpedientes";
import {
  VistaOficina,
  type CampoFormulario,
  type Columna,
} from "./VistaOficina";

const ESTADOS = [
  "pendiente de presentar",
  "presentada",
  "subsanación",
  "concedida",
  "denegada",
  "visada",
];

export default function Licencias() {
  const { opciones, etiqueta } = useExpedientes();
  const hechos = useQuery({
    queryKey: ["oficina", "hechos"],
    queryFn: obtenerHechos,
    staleTime: 30_000,
  });
  const tramites = new Map(
    (hechos.data?.licencias.tramites ?? []).map((fila) => [fila.id, fila]),
  );

  const campos: CampoFormulario[] = [
    {
      k: "expedienteId",
      etiqueta: "Expediente",
      tipo: "select",
      obligatorio: true,
      opciones,
    },
    {
      k: "tramite",
      etiqueta: "Trámite",
      obligatorio: true,
      placeholder: "p. ej. obra menor",
    },
    { k: "organismo", etiqueta: "Organismo" },
    { k: "fechaSolicitud", etiqueta: "Fecha de solicitud", tipo: "date" },
    { k: "refExpediente", etiqueta: "Ref. en organismo" },
    {
      k: "estado",
      etiqueta: "Estado",
      tipo: "select",
      opciones: ESTADOS.map((estado) => ({ valor: estado, etiqueta: estado })),
    },
    { k: "notas", etiqueta: "Notas", tipo: "textarea" },
  ];

  const columnas: Array<Columna<Licencia>> = [
    { clave: "tramite", etiqueta: "Trámite" },
    { clave: "organismo", etiqueta: "Organismo" },
    { clave: "fechaSolicitud", etiqueta: "Solicitud" },
    { clave: "estado", etiqueta: "Estado" },
    { clave: "refExpediente", etiqueta: "Ref. expediente" },
    {
      clave: "notas",
      etiqueta: "Notas",
      render: (licencia) => <CeldaTexto valor={licencia.notas} />,
    },
    {
      clave: "expedienteId",
      etiqueta: "Expediente",
      render: (licencia) => etiqueta(licencia.expedienteId),
    },
    {
      clave: "diasDesdeSolicitud",
      etiqueta: "Días",
      render: (licencia) => {
        const hecho = tramites.get(licencia.id);
        return hecho?.diasDesdeSolicitud === null ||
          hecho?.diasDesdeSolicitud === undefined
          ? "—"
          : `${hecho.diasDesdeSolicitud}`;
      },
    },
    {
      clave: "atascada",
      etiqueta: "Plazo",
      render: (licencia) => {
        const hecho = tramites.get(licencia.id);
        if (!hecho) {
          return "—";
        }
        return hecho.atascada ? (
          <span className="rounded-full bg-red-100 px-2 py-0.5 text-xs font-medium text-red-700">
            Atascada
          </span>
        ) : (
          <span className="text-xs text-slate-500">En plazo</span>
        );
      },
    },
  ];

  return (
    <VistaOficina<Licencia>
      titulo="Licencias"
      descripcion="Trámites y licencias del asiento, con el plazo de más de 60 días calculado en servidor."
      clave="licencias"
      etiquetaNuevo="Nueva licencia"
      listar={listarLicencias}
      crear={(item) => crearLicencia(item as unknown as EntradaLicencia)}
      actualizar={(id, item) =>
        actualizarLicencia(id, item as unknown as Partial<EntradaLicencia>)
      }
      borrar={borrarLicencia}
      campos={campos}
      columnas={columnas}
      aValores={(licencia) => ({
        expedienteId: licencia.expedienteId,
        tramite: licencia.tramite,
        organismo: licencia.organismo ?? "",
        fechaSolicitud: licencia.fechaSolicitud ?? "",
        refExpediente: licencia.refExpediente ?? "",
        estado: licencia.estado ?? "",
        notas: licencia.notas ?? "",
      })}
      etiquetaBorrado={(licencia) => licencia.tramite}
    >
      <PanelHechosLicencias />
    </VistaOficina>
  );
}
