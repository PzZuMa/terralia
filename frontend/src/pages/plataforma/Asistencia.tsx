import { useState, type FormEvent } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { LifeBuoy, Search } from "lucide-react";

import { mensajeErrorPlataforma } from "@/api/errores";
import { listarEstudios, listarUsuarios } from "@/api/plataforma";
import { etiquetaRol } from "@/lib/roles";
import type { UsuarioPlataforma } from "@/types/plataforma";

import { GestionAsistencia } from "./GestionAsistencia";

export default function Asistencia() {
  const queryClient = useQueryClient();
  const [texto, setTexto] = useState("");
  const [q, setQ] = useState("");
  const [asientoId, setAsientoId] = useState("");
  const [activo, setActivo] = useState("");
  const [seleccionado, setSeleccionado] =
    useState<UsuarioPlataforma | null>(null);

  const estudios = useQuery({
    queryKey: ["plataforma", "estudios"],
    queryFn: listarEstudios,
  });

  const consulta = useQuery({
    queryKey: ["plataforma", "asistencia", q, asientoId, activo],
    queryFn: () =>
      listarUsuarios({
        q: q.trim() || undefined,
        asiento_id: asientoId || undefined,
        activo: activo === "" ? undefined : activo === "true",
      }),
  });

  const invalidar = async () => {
    await queryClient.invalidateQueries({
      queryKey: ["plataforma", "asistencia"],
    });
    await queryClient.invalidateQueries({
      queryKey: ["plataforma", "usuarios"],
    });
    await queryClient.invalidateQueries({
      queryKey: ["plataforma", "estado"],
    });
  };

  const buscar = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setQ(texto);
  };

  return (
    <section className="space-y-6">
      <header className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <h1 className="text-3xl font-semibold text-slate-950">Asistencia</h1>
          <p className="mt-2 max-w-2xl text-sm leading-6 text-slate-600">
            Busca a cualquier usuario de estudio por email, nombre o código y
            ayúdale con el acceso: restablecer contraseña, consultar su código o
            activar/desactivar la cuenta.
          </p>
        </div>
        <span className="inline-flex items-center gap-2 rounded-full border border-slate-200 bg-white px-3 py-1.5 text-xs font-medium text-slate-600">
          <LifeBuoy className="h-4 w-4" />
          Soporte de plataforma
        </span>
      </header>

      <form
        onSubmit={buscar}
        className="flex flex-wrap items-end gap-3 rounded-lg border border-slate-200 bg-white p-4 shadow-sm"
      >
        <label className="block min-w-64 flex-1">
          <span className="mb-1 block text-xs font-medium text-slate-600">
            Buscar por email, nombre o código
          </span>
          <div className="relative">
            <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
            <input
              value={texto}
              onChange={(event) => setTexto(event.target.value)}
              placeholder="usuario@estudio.es o TER-…"
              className="w-full rounded-md border border-slate-300 py-2 pl-9 pr-3 text-sm"
            />
          </div>
        </label>
        <label className="block">
          <span className="mb-1 block text-xs font-medium text-slate-600">
            Estudio
          </span>
          <select
            value={asientoId}
            onChange={(event) => setAsientoId(event.target.value)}
            className="rounded-md border border-slate-300 px-3 py-2 text-sm"
          >
            <option value="">Todos</option>
            {(estudios.data ?? []).map((estudio) => (
              <option key={estudio.id} value={estudio.id}>
                {estudio.codigo}
              </option>
            ))}
          </select>
        </label>
        <label className="block">
          <span className="mb-1 block text-xs font-medium text-slate-600">
            Estado
          </span>
          <select
            value={activo}
            onChange={(event) => setActivo(event.target.value)}
            className="rounded-md border border-slate-300 px-3 py-2 text-sm"
          >
            <option value="">Todos</option>
            <option value="true">Activos</option>
            <option value="false">Inactivos</option>
          </select>
        </label>
        <button
          type="submit"
          className="rounded-md border border-slate-300 px-3 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50"
        >
          Buscar
        </button>
      </form>

      <section className="rounded-lg border border-slate-200 bg-white shadow-sm">
        <h2 className="border-b border-slate-200 px-5 py-3 text-lg font-semibold text-slate-950">
          Usuarios de estudio
        </h2>
        {consulta.isLoading ? (
          <p className="px-5 py-4 text-sm text-slate-500">Cargando usuarios…</p>
        ) : null}
        {consulta.isError ? (
          <p className="px-5 py-4 text-sm text-red-700">
            {mensajeErrorPlataforma(consulta.error)}
          </p>
        ) : null}
        {consulta.data ? (
          <table
            className="min-w-full divide-y divide-slate-200 text-sm"
            data-testid="asistencia-tabla"
          >
            <thead className="bg-slate-50 text-left text-xs uppercase tracking-wide text-slate-500">
              <tr>
                <th className="px-5 py-3">Email</th>
                <th className="px-5 py-3">Código</th>
                <th className="px-5 py-3">Nombre</th>
                <th className="px-5 py-3">Rol</th>
                <th className="px-5 py-3">Estudio</th>
                <th className="px-5 py-3">Estado</th>
                <th className="px-5 py-3">Último acceso</th>
                <th className="px-5 py-3" />
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {consulta.data.map((usuario) => (
                <tr key={usuario.id}>
                  <td className="px-5 py-3 font-medium text-slate-900">
                    {usuario.email}
                  </td>
                  <td className="px-5 py-3">
                    <code className="select-all font-mono text-xs text-slate-600">
                      {usuario.codigo ?? "—"}
                    </code>
                  </td>
                  <td className="px-5 py-3 text-slate-700">
                    {usuario.full_name}
                  </td>
                  <td className="px-5 py-3 text-slate-700">
                    {etiquetaRol(usuario.role)}
                  </td>
                  <td className="px-5 py-3 text-slate-700">
                    {usuario.asiento_codigo}
                  </td>
                  <td className="px-5 py-3">
                    <span
                      className={
                        usuario.is_active
                          ? "rounded-full bg-emerald-50 px-2 py-1 text-xs font-medium text-emerald-700"
                          : "rounded-full bg-slate-100 px-2 py-1 text-xs font-medium text-slate-600"
                      }
                    >
                      {usuario.is_active ? "Activo" : "Inactivo"}
                    </span>
                  </td>
                  <td className="px-5 py-3 text-slate-500">
                    {usuario.last_login
                      ? new Date(usuario.last_login).toLocaleString("es-ES")
                      : "Nunca"}
                  </td>
                  <td className="px-5 py-3 text-right">
                    <button
                      type="button"
                      onClick={() => setSeleccionado(usuario)}
                      className="font-medium text-slate-900 underline-offset-2 hover:underline"
                    >
                      Asistir
                    </button>
                  </td>
                </tr>
              ))}
              {consulta.data.length === 0 ? (
                <tr>
                  <td colSpan={8} className="px-5 py-4 text-sm text-slate-500">
                    No hay usuarios que coincidan con la búsqueda.
                  </td>
                </tr>
              ) : null}
            </tbody>
          </table>
        ) : null}
      </section>

      {seleccionado ? (
        <GestionAsistencia
          key={seleccionado.id}
          usuario={seleccionado}
          onChanged={invalidar}
          onClose={() => setSeleccionado(null)}
        />
      ) : null}
    </section>
  );
}
