import { Check, Minus } from "lucide-react";

import { ROLES_USUARIO } from "@/lib/roles";
import type { RolUsuario } from "@/types";

interface Capacidades {
  certificaciones: boolean;
  economia: boolean;
  datosEstudio: boolean;
  usuarios: boolean;
  jefatura: boolean;
  organizacion: boolean;
}

/**
 * Diferencias efectivas entre los roles del asiento. ``jefatura`` agrupa las
 * capacidades que el servidor reserva a socio/estudio/gestor (horas de todo el
 * equipo, exportación global y pronunciamiento del acta); ``organizacion``
 * agrupa los ciclos y la cadencia de Organización.
 */
const CAPACIDADES: Record<RolUsuario, Capacidades> = {
  delineante: {
    certificaciones: false,
    economia: false,
    datosEstudio: false,
    usuarios: false,
    jefatura: false,
    organizacion: false,
  },
  operator: {
    certificaciones: true,
    economia: false,
    datosEstudio: false,
    usuarios: false,
    jefatura: false,
    organizacion: false,
  },
  tecnico: {
    certificaciones: true,
    economia: false,
    datosEstudio: false,
    usuarios: false,
    jefatura: false,
    organizacion: false,
  },
  socio: {
    certificaciones: true,
    economia: true,
    datosEstudio: false,
    usuarios: false,
    jefatura: true,
    organizacion: false,
  },
  estudio: {
    certificaciones: true,
    economia: true,
    datosEstudio: true,
    usuarios: false,
    jefatura: true,
    organizacion: true,
  },
  gestor: {
    certificaciones: true,
    economia: true,
    datosEstudio: true,
    usuarios: true,
    jefatura: true,
    organizacion: true,
  },
};

function Celda({ permite }: { permite: boolean }) {
  return (
    <td className="px-2 py-2 text-center align-middle">
      <span className="sr-only">{permite ? "Sí" : "No"}</span>
      {permite ? (
        <Check
          className="mx-auto h-4 w-4 text-emerald-600"
          aria-hidden="true"
        />
      ) : (
        <Minus className="mx-auto h-4 w-4 text-slate-300" aria-hidden="true" />
      )}
    </td>
  );
}

interface Props {
  /** Rol seleccionado en el formulario; se resalta en la tabla. */
  rolActual?: string;
  /** En oficina no se puede asignar gestor; se oculta su fila. */
  incluirGestor?: boolean;
  className?: string;
}

export function DiferenciasRoles({
  rolActual,
  incluirGestor = true,
  className = "",
}: Props) {
  const roles = ROLES_USUARIO.filter(
    (opcion) => incluirGestor || opcion.valor !== "gestor",
  );

  return (
    <section
      className={`rounded-lg border border-slate-200 bg-slate-50/70 p-3 ${className}`}
      data-testid="diferencias-roles"
    >
      <div className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-1">
        <h3 className="text-sm font-semibold text-slate-800">
          Diferencias entre roles
        </h3>
        <span className="text-[11px] text-slate-500">De menos a más permisos</span>
      </div>
      <p className="mt-1 text-[11px] leading-5 text-slate-500">
        Todos operan la oficina diaria (clientes, expedientes, tareas, mesa…);
        la tabla muestra lo que añade cada rol.
      </p>

      <div className="mt-2 overflow-x-auto">
        <table className="w-full min-w-[620px] border-collapse text-left text-[11px]">
          <thead>
            <tr className="text-[10px] uppercase tracking-wide text-slate-500">
              <th className="px-2 py-1.5 font-semibold">Rol</th>
              <th className="px-2 py-1.5 text-center font-semibold">Certif.</th>
              <th className="px-2 py-1.5 text-center font-semibold">Economía</th>
              <th className="px-2 py-1.5 text-center font-semibold">
                Datos estudio
              </th>
              <th className="px-2 py-1.5 text-center font-semibold">Usuarios</th>
              <th className="px-2 py-1.5 text-center font-semibold">Jefatura</th>
              <th className="px-2 py-1.5 text-center font-semibold">
                Organización
              </th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-200/80">
            {roles.map((opcion) => {
              const capacidad = CAPACIDADES[opcion.valor];
              const actual = opcion.valor === rolActual;
              return (
                <tr
                  key={opcion.valor}
                  className={actual ? "bg-amber-50" : undefined}
                >
                  <th
                    scope="row"
                    className="whitespace-nowrap px-2 py-2 text-left font-medium text-slate-800"
                  >
                    {opcion.etiqueta}
                    {actual ? (
                      <span className="ml-1.5 rounded bg-amber-100 px-1.5 py-0.5 text-[10px] font-semibold text-amber-800">
                        actual
                      </span>
                    ) : null}
                  </th>
                  <Celda permite={capacidad.certificaciones} />
                  <Celda permite={capacidad.economia} />
                  <Celda permite={capacidad.datosEstudio} />
                  <Celda permite={capacidad.usuarios} />
                  <Celda permite={capacidad.jefatura} />
                  <Celda permite={capacidad.organizacion} />
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>

      <p className="mt-2 text-[11px] leading-5 text-slate-500">
        Operador y Técnico tienen hoy los mismos permisos; su diferencia es
        organizativa. <strong>Jefatura</strong>: ver y borrar las horas de todo
        el equipo, exportar los datos y emitir el pronunciamiento del acta.{" "}
        <strong>Organización</strong>: lanzar ciclos y cambiar la cadencia.
        {incluirGestor
          ? null
          : " El rol Gestor solo lo asigna plataforma."}
      </p>
    </section>
  );
}
