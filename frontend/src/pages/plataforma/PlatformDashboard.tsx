import { useQuery } from "@tanstack/react-query";
import { Activity, Building2, ShieldCheck, Users } from "lucide-react";
import type { ReactNode } from "react";
import { Link } from "react-router-dom";

import { mensajeErrorPlataforma } from "@/api/errores";
import { obtenerEstado } from "@/api/plataforma";

function Tarjeta({
  titulo,
  valor,
  detalle,
  icono,
}: {
  titulo: string;
  valor: string;
  detalle: string;
  icono: ReactNode;
}) {
  return (
    <article className="panel-card p-5 shadow-sm">
      <div className="flex items-center justify-between gap-3">
        <h2 className="text-sm font-medium text-tinta-2">{titulo}</h2>
        <span className="text-tinta-3">{icono}</span>
      </div>
      <p className="mt-3 text-3xl font-bold text-acento">{valor}</p>
      <p className="mt-1 text-[11px] uppercase tracking-wide text-tinta-3">
        {detalle}
      </p>
    </article>
  );
}

export default function PlatformDashboard() {
  const consulta = useQuery({
    queryKey: ["plataforma", "estado"],
    queryFn: obtenerEstado,
    refetchOnMount: "always",
    staleTime: 0,
  });

  return (
    <section className="space-y-6">
      <header>
        <p className="text-xs font-medium uppercase tracking-[0.18em] text-slate-500">
          Backoffice
        </p>
        <h1 className="mt-1 text-3xl font-semibold text-slate-950">
          Plataforma
        </h1>
        <p className="mt-2 max-w-2xl text-sm leading-6 text-slate-600">
          Administra los estudios, sus usuarios y las cuentas de plataforma.
          Desde aquí no se accede a los datos de negocio de ningún estudio: eso
          es la oficina de cada asiento.
        </p>
      </header>

      {consulta.isLoading ? (
        <p className="text-sm text-slate-500">Cargando estado…</p>
      ) : null}
      {consulta.isError ? (
        <p className="rounded-md bg-red-50 px-3 py-2 text-sm text-red-700">
          {mensajeErrorPlataforma(consulta.error)}
        </p>
      ) : null}

      {consulta.data ? (
        <>
          <div
            className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4"
            data-testid="plataforma-estado"
          >
            <Tarjeta
              titulo="Estudios"
              valor={`${consulta.data.asientos.activos} / ${consulta.data.asientos.total}`}
              detalle="activos / totales"
              icono={<Building2 className="h-5 w-5" />}
            />
            <Tarjeta
              titulo="Usuarios de estudio"
              valor={`${consulta.data.usuarios.activos} / ${consulta.data.usuarios.total}`}
              detalle="activos / totales"
              icono={<Users className="h-5 w-5" />}
            />
            <Tarjeta
              titulo="Admins de plataforma"
              valor={String(consulta.data.usuarios.plataforma)}
              detalle="cuentas con acceso al backoffice"
              icono={<ShieldCheck className="h-5 w-5" />}
            />
            <Tarjeta
              titulo="Ledger"
              valor={String(consulta.data.ledger.eventos)}
              detalle={
                consulta.data.ledger.ok
                  ? "cadena verificada"
                  : `cadena rota en ${consulta.data.ledger.roto_en}`
              }
              icono={<Activity className="h-5 w-5" />}
            />
          </div>

          <div className="grid gap-4 lg:grid-cols-2">
            <section className="rounded-lg border border-slate-200 bg-white p-5 shadow-sm">
              <h2 className="text-lg font-semibold text-slate-950">
                Salud del sistema
              </h2>
              <dl className="mt-3 grid grid-cols-2 gap-2 text-sm">
                <dt className="text-slate-500">Aplicación</dt>
                <dd className="text-slate-900">{consulta.data.app}</dd>
                <dt className="text-slate-500">Versión</dt>
                <dd className="text-slate-900">{consulta.data.version}</dd>
                <dt className="text-slate-500">Entorno</dt>
                <dd className="text-slate-900">{consulta.data.entorno}</dd>
                <dt className="text-slate-500">Estado</dt>
                <dd className="font-medium text-emerald-700">
                  {consulta.data.salud}
                </dd>
              </dl>
            </section>

            <section className="rounded-lg border border-slate-200 bg-white p-5 shadow-sm">
              <h2 className="text-lg font-semibold text-slate-950">
                Accesos rápidos
              </h2>
              <div className="mt-3 flex flex-col gap-2 text-sm">
                <Link
                  to="/plataforma/estudios"
                  className="rounded-md border border-slate-200 px-3 py-2 font-medium text-slate-700 hover:bg-slate-50"
                >
                  Crear un estudio
                </Link>
                <Link
                  to="/plataforma/usuarios"
                  className="rounded-md border border-slate-200 px-3 py-2 font-medium text-slate-700 hover:bg-slate-50"
                >
                  Crear y gestionar usuarios de estudio
                </Link>
                <Link
                  to="/plataforma/admins"
                  className="rounded-md border border-slate-200 px-3 py-2 font-medium text-slate-700 hover:bg-slate-50"
                >
                  Gestionar admins de plataforma
                </Link>
                <Link
                  to="/plataforma/asistencia"
                  className="rounded-md border border-slate-200 px-3 py-2 font-medium text-slate-700 hover:bg-slate-50"
                >
                  Asistencia a usuarios
                </Link>
                <Link
                  to="/plataforma/auditoria"
                  className="rounded-md border border-slate-200 px-3 py-2 font-medium text-slate-700 hover:bg-slate-50"
                >
                  Consultar trazas de auditoría
                </Link>
                <Link
                  to="/plataforma/perfil"
                  className="rounded-md border border-slate-200 px-3 py-2 font-medium text-slate-700 hover:bg-slate-50"
                >
                  Mi perfil y contraseña
                </Link>
              </div>
            </section>
          </div>
        </>
      ) : null}
    </section>
  );
}
