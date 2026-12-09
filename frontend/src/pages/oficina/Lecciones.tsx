import { useMutation, useQueryClient } from "@tanstack/react-query";
import { ArrowRight } from "lucide-react";
import { useState } from "react";

import { mensajeError } from "@/api/errores";
import {
  actualizarLeccion,
  aplicarLeccionATarea,
  borrarLeccion,
  crearLeccion,
  listarLecciones,
} from "@/api/oficina";
import type { EntradaLeccion, Leccion } from "@/types/oficina";
import { CeldaTexto } from "@/components/CeldaTexto";

import { useExpedientes } from "./useExpedientes";
import {
  VistaOficina,
  type CampoFormulario,
  type Columna,
} from "./VistaOficina";

const AMBITOS = ["técnica", "gestión", "coordinación", "cliente", "proveedor"];

/**
 * Acción «→ Tarea» del legacy, servida por una única operación del backend:
 * crea la tarea de aplicación y marca la lección como aplicada.
 */
function BotonTarea({ leccion }: { leccion: Leccion }) {
  const queryClient = useQueryClient();
  const [error, setError] = useState<string | null>(null);
  const mutacion = useMutation({
    mutationFn: () => aplicarLeccionATarea(leccion.id),
    onSuccess: async () => {
      setError(null);
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ["oficina", "lecciones"] }),
        queryClient.invalidateQueries({ queryKey: ["oficina", "tareas"] }),
      ]);
    },
    onError: (fallo) => setError(mensajeError(fallo)),
  });

  return (
    <>
      <button
        type="button"
        aria-label={`Crear tarea de ${leccion.titulo}`}
        title="Crear tarea de aplicación en el expediente"
        disabled={mutacion.isPending}
        onClick={() => mutacion.mutate()}
        className="inline-flex items-center gap-1 rounded-md border border-slate-200 px-2 py-1 text-xs font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-50"
      >
        <ArrowRight className="h-3 w-3" />
        Tarea
      </button>
      {error ? (
        <span title={error} className="text-xs font-medium text-red-700">
          !
        </span>
      ) : null}
    </>
  );
}

export default function Lecciones() {
  const { opciones, etiqueta } = useExpedientes();

  const campos: CampoFormulario[] = [
    { k: "fecha", etiqueta: "Fecha", tipo: "date", obligatorio: true },
    {
      k: "ambito",
      etiqueta: "Ámbito",
      tipo: "select",
      opciones: AMBITOS.map((ambito) => ({ valor: ambito, etiqueta: ambito })),
    },
    {
      k: "titulo",
      etiqueta: "Lección",
      obligatorio: true,
      placeholder: "p. ej. Verificar replanteo antes de cimentar",
    },
    {
      k: "detalle",
      etiqueta: "Qué pasó y qué cambiar",
      tipo: "textarea",
      obligatorio: true,
    },
    {
      k: "expedienteId",
      etiqueta: "Expediente",
      tipo: "select",
      opciones,
    },
    { k: "aplicada", etiqueta: "¿Aplicada ya?", tipo: "checkbox" },
  ];

  const columnas: Array<Columna<Leccion>> = [
    { clave: "fecha", etiqueta: "Fecha" },
    { clave: "ambito", etiqueta: "Ámbito" },
    { clave: "titulo", etiqueta: "Lección" },
    {
      clave: "detalle",
      etiqueta: "Detalle",
      render: (leccion) => <CeldaTexto valor={leccion.detalle} />,
    },
    {
      clave: "expedienteId",
      etiqueta: "Expediente",
      render: (leccion) => etiqueta(leccion.expedienteId),
    },
    {
      clave: "aplicada",
      etiqueta: "Aplicación",
      render: (leccion) =>
        leccion.aplicada ? (
          <span className="rounded-full bg-emerald-100 px-2 py-0.5 text-xs font-medium text-emerald-700">
            aplicada
          </span>
        ) : (
          <span className="rounded-full bg-amber-100 px-2 py-0.5 text-xs font-medium text-amber-700">
            pendiente de aplicar
          </span>
        ),
    },
  ];

  return (
    <VistaOficina<Leccion>
      titulo="Lecciones aprendidas"
      descripcion="Cada incidencia que enseñe algo merece una fila: qué pasó y qué cambiar. La acción «→ Tarea» crea la tarea de aplicación."
      clave="lecciones"
      etiquetaNuevo="Nueva lección"
      listar={listarLecciones}
      crear={(item) => crearLeccion(item as unknown as EntradaLeccion)}
      actualizar={(id, item) =>
        actualizarLeccion(id, item as unknown as Partial<EntradaLeccion>)
      }
      borrar={borrarLeccion}
      campos={campos}
      columnas={columnas}
      aValores={(leccion) => ({
        fecha: leccion.fecha,
        ambito: leccion.ambito ?? "",
        titulo: leccion.titulo,
        detalle: leccion.detalle,
        expedienteId: leccion.expedienteId ?? "",
        aplicada: String(leccion.aplicada),
      })}
      etiquetaBorrado={(leccion) => leccion.titulo}
      accionesExtra={(leccion) => <BotonTarea leccion={leccion} />}
    />
  );
}
