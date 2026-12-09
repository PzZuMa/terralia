import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Building2 } from "lucide-react";
import { useState, type FormEvent } from "react";

import {
  esSinPermiso,
  obtenerEstudio,
  guardarEstudio,
  TEXTO_SIN_PERMISO,
} from "@/api/estudio";
import { mensajeError } from "@/api/errores";
import type { Estudio as DatosEstudio } from "@/types/estudio";

const CAMPOS: Array<{
  clave: keyof DatosEstudio;
  etiqueta: string;
  requerido?: boolean;
}> = [
  { clave: "nombre", etiqueta: "Nombre del estudio", requerido: true },
  { clave: "cif", etiqueta: "CIF" },
  { clave: "direccion", etiqueta: "Dirección" },
  { clave: "telefono", etiqueta: "Teléfono" },
  { clave: "email", etiqueta: "Email" },
  { clave: "colegiado", etiqueta: "Nº colegiado (titular)" },
  { clave: "polizaRc", etiqueta: "Póliza RC (nº / vencimiento)" },
  { clave: "iban", etiqueta: "IBAN (facturación)" },
];

const clase =
  "w-full rounded-md border border-slate-300 px-3 py-2 text-sm outline-none focus:border-slate-500 focus:ring-2 focus:ring-slate-200";

function Formulario({ inicial }: { inicial: DatosEstudio }) {
  const queryClient = useQueryClient();
  const [formulario, setFormulario] = useState<DatosEstudio>(inicial);
  const [guardado, setGuardado] = useState(false);

  const guardar = useMutation({
    mutationFn: (datos: DatosEstudio) => guardarEstudio(datos),
    onSuccess: async () => {
      setGuardado(true);
      await queryClient.invalidateQueries({ queryKey: ["estudio"] });
      await queryClient.invalidateQueries({ queryKey: ["estudio-datos"] });
    },
  });

  const enviar = (evento: FormEvent<HTMLFormElement>) => {
    evento.preventDefault();
    setGuardado(false);
    guardar.mutate(formulario);
  };

  return (
    <form
      onSubmit={enviar}
      className="max-w-3xl rounded-lg border border-slate-200 bg-white p-5"
    >
      {guardar.error ? (
        <p className="mb-4 rounded-md bg-red-50 px-3 py-2 text-sm text-red-700">
          {esSinPermiso(guardar.error)
            ? TEXTO_SIN_PERMISO
            : mensajeError(guardar.error)}
        </p>
      ) : null}
      <div className="grid gap-4 sm:grid-cols-2">
        {CAMPOS.map((campo) => (
          <label
            key={campo.clave}
            htmlFor={`estudio-${campo.clave}`}
            className="block"
          >
            <span className="mb-1 block text-sm font-medium text-slate-700">
              {campo.etiqueta}
              {campo.requerido ? " *" : ""}
            </span>
            <input
              id={`estudio-${campo.clave}`}
              type="text"
              required={campo.requerido}
              value={formulario[campo.clave]}
              onChange={(evento) =>
                setFormulario({
                  ...formulario,
                  [campo.clave]: evento.target.value,
                })
              }
              className={clase}
            />
          </label>
        ))}
      </div>
      <div className="mt-5 flex items-center gap-3">
        <button
          type="submit"
          disabled={guardar.isPending}
          className="rounded-md bg-slate-950 px-4 py-2 text-sm font-medium text-white hover:bg-slate-800 disabled:opacity-60"
        >
          {guardar.isPending ? "Guardando..." : "Guardar datos del estudio"}
        </button>
        {guardado ? (
          <span className="text-sm text-emerald-700">
            Datos del estudio guardados.
          </span>
        ) : null}
      </div>
    </form>
  );
}

/**
 * Datos del estudio: documento por asiento con los ocho campos del legacy.
 * El PUT reemplaza el documento entero; no hay borrado.
 */
export default function Estudio() {
  const consulta = useQuery({
    queryKey: ["estudio"],
    queryFn: obtenerEstudio,
  });

  return (
    <div className="space-y-6">
      <header>
        <p className="text-sm font-medium text-slate-500">Oficina</p>
        <h1 className="mt-1 flex items-center gap-2 text-2xl font-semibold tracking-tight text-slate-950">
          <Building2 className="h-5 w-5 text-slate-400" />
          Datos del estudio
        </h1>
        <p className="mt-1 max-w-2xl text-sm text-slate-500">
          Identificación y datos de facturación del estudio. El guardado
          reemplaza el documento completo. Solo el estudio titular puede verlo
          y editarlo.
        </p>
      </header>

      {consulta.error ? (
        <p className="rounded-md bg-red-50 px-3 py-2 text-sm text-red-700">
          {esSinPermiso(consulta.error)
            ? TEXTO_SIN_PERMISO
            : mensajeError(consulta.error)}
        </p>
      ) : null}

      {consulta.isLoading ? (
        <p className="text-sm text-slate-500">Cargando...</p>
      ) : consulta.data ? (
        <Formulario inicial={consulta.data} />
      ) : null}
    </div>
  );
}
