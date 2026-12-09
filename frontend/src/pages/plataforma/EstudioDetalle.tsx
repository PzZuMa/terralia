import { useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Pencil, Plus, Trash2 } from "lucide-react";
import { Link, useNavigate, useParams } from "react-router-dom";

import { mensajeErrorPlataforma } from "@/api/errores";
import {
  actualizarEstudio,
  borrarEstudio,
  crearUsuarioEstudio,
  listarEstudios,
  listarUsuariosEstudio,
  obtenerEstudio,
  obtenerResumenBorradoEstudio,
} from "@/api/plataforma";
import { Modal } from "@/components/Modal";
import { DiferenciasRoles } from "@/components/DiferenciasRoles";
import type { UsuarioPlataforma } from "@/types/plataforma";
import { descripcionRol } from "@/lib/roles";
import { ROLES_USUARIO, etiquetaRol } from "@/lib/plataforma";

import { GestionUsuario } from "./GestionUsuario";

const FORM_USUARIO = {
  email: "",
  fullName: "",
  password: "",
  role: "operator",
};

export default function EstudioDetalle() {
  const { id = "" } = useParams<{ id: string }>();
  const navigate = useNavigate();
  const queryClient = useQueryClient();

  const [editar, setEditar] = useState<{
    nombre: string;
    activo: boolean;
  } | null>(null);
  const [errorEditar, setErrorEditar] = useState<string | null>(null);
  const [altaUsuario, setAltaUsuario] = useState(false);
  const [form, setForm] = useState(FORM_USUARIO);
  const [errorUsuario, setErrorUsuario] = useState<string | null>(null);
  const [borradoAbierto, setBorradoAbierto] = useState(false);
  const [confirmacion, setConfirmacion] = useState("");
  const [errorBorrado, setErrorBorrado] = useState<string | null>(null);
  const [seleccionado, setSeleccionado] = useState<UsuarioPlataforma | null>(
    null,
  );
  const [mensaje, setMensaje] = useState<string | null>(null);

  const estudio = useQuery({
    queryKey: ["plataforma", "estudio", id],
    queryFn: () => obtenerEstudio(id),
    enabled: Boolean(id),
  });
  const usuarios = useQuery({
    queryKey: ["plataforma", "estudio", id, "usuarios"],
    queryFn: () => listarUsuariosEstudio(id),
    enabled: Boolean(id),
  });
  const estudios = useQuery({
    queryKey: ["plataforma", "estudios"],
    queryFn: listarEstudios,
  });
  const resumenBorrado = useQuery({
    queryKey: ["plataforma", "estudio", id, "borrado"],
    queryFn: () => obtenerResumenBorradoEstudio(id),
    enabled: Boolean(id) && borradoAbierto,
    staleTime: 0,
    refetchOnMount: "always",
  });

  const invalidar = async () => {
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: ["plataforma", "estudio", id] }),
      queryClient.invalidateQueries({
        queryKey: ["plataforma", "estudio", id, "usuarios"],
      }),
      queryClient.invalidateQueries({ queryKey: ["plataforma", "estudios"] }),
      queryClient.invalidateQueries({ queryKey: ["plataforma", "usuarios"] }),
    ]);
  };

  const guardarEstudio = useMutation({
    mutationFn: () =>
      actualizarEstudio(id, {
        nombre: editar?.nombre ?? "",
        activo: editar?.activo ?? true,
      }),
    onSuccess: async () => {
      setErrorEditar(null);
      setEditar(null);
      setMensaje("Estudio actualizado.");
      await invalidar();
    },
    onError: (err) => setErrorEditar(mensajeErrorPlataforma(err)),
  });

  const crearUsuario = useMutation({
    mutationFn: () =>
      crearUsuarioEstudio(id, {
        email: form.email,
        full_name: form.fullName,
        password: form.password,
        role: form.role,
      }),
    onSuccess: async () => {
      setForm(FORM_USUARIO);
      setErrorUsuario(null);
      setAltaUsuario(false);
      setMensaje("Usuario creado y asignado al estudio.");
      await invalidar();
    },
    onError: (err) => setErrorUsuario(mensajeErrorPlataforma(err)),
  });

  const eliminarEstudio = useMutation({
    mutationFn: () => borrarEstudio(id, confirmacion),
    onSuccess: async () => {
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ["plataforma", "estudios"] }),
        queryClient.invalidateQueries({ queryKey: ["plataforma", "usuarios"] }),
      ]);
      navigate("/plataforma/estudios", { replace: true });
    },
    onError: (err) => setErrorBorrado(mensajeErrorPlataforma(err)),
  });

  const enviarEstudio = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setErrorEditar(null);
    guardarEstudio.mutate();
  };

  const enviarUsuario = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setErrorUsuario(null);
    crearUsuario.mutate();
  };

  if (!id) {
    return null;
  }

  return (
    <section className="space-y-6">
      <nav className="text-sm text-slate-500">
        <Link to="/plataforma/estudios" className="hover:underline">
          Estudios
        </Link>
        <span className="px-2">/</span>
        <span className="text-slate-700">{estudio.data?.codigo ?? id}</span>
      </nav>

      {estudio.isLoading ? (
        <p className="text-sm text-slate-500">Cargando estudio…</p>
      ) : null}
      {estudio.isError ? (
        <p className="rounded-md bg-red-50 px-3 py-2 text-sm text-red-700">
          {mensajeErrorPlataforma(estudio.error)}
        </p>
      ) : null}

      {estudio.data ? (
        <>
          <header className="flex flex-wrap items-start justify-between gap-4">
            <div>
              <p className="text-xs font-medium uppercase tracking-wide text-slate-500">
                {estudio.data.codigo}
              </p>
              <h1 className="mt-1 text-3xl font-semibold text-slate-950">
                {estudio.data.nombre}
              </h1>
              <div className="mt-2 flex flex-wrap items-center gap-3 text-sm text-slate-500">
                <span
                  className={
                    estudio.data.activo
                      ? "rounded-full bg-emerald-50 px-2 py-1 text-xs font-medium text-emerald-700"
                      : "rounded-full bg-slate-100 px-2 py-1 text-xs font-medium text-slate-600"
                  }
                >
                  {estudio.data.activo ? "Activo" : "Inactivo"}
                </span>
                <span>
                  {estudio.data.usuarios_activos} de {estudio.data.usuarios}{" "}
                  usuarios activos
                </span>
                <span>
                  Creado el{" "}
                  {new Date(estudio.data.created_at).toLocaleDateString("es-ES")}
                </span>
              </div>
            </div>
            <div className="flex flex-wrap gap-2">
              <button
                type="button"
                onClick={() => {
                  setErrorEditar(null);
                  setEditar({
                    nombre: estudio.data.nombre,
                    activo: estudio.data.activo,
                  });
                }}
                className="inline-flex items-center gap-2 rounded-md border border-slate-300 px-3 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50"
              >
                <Pencil className="h-4 w-4" />
                Editar estudio
              </button>
              <button
                type="button"
                onClick={() => {
                  setForm(FORM_USUARIO);
                  setErrorUsuario(null);
                  setAltaUsuario(true);
                }}
                className="inline-flex items-center gap-2 rounded-md bg-slate-950 px-3 py-2 text-sm font-medium text-white hover:bg-slate-800"
              >
                <Plus className="h-4 w-4" />
                Nuevo usuario
              </button>
              <button
                type="button"
                onClick={() => {
                  setConfirmacion("");
                  setErrorBorrado(null);
                  setBorradoAbierto(true);
                }}
                className="inline-flex items-center gap-2 rounded-md border border-red-200 px-3 py-2 text-sm font-medium text-red-700 hover:bg-red-50"
              >
                <Trash2 className="h-4 w-4" />
                Borrar estudio
              </button>
            </div>
          </header>

          {mensaje ? (
            <p className="rounded-md bg-emerald-50 px-3 py-2 text-sm text-emerald-700">
              {mensaje}
            </p>
          ) : null}

          <section className="rounded-lg border border-slate-200 bg-white shadow-sm">
            <div className="flex items-center justify-between border-b border-slate-200 px-5 py-3">
              <h2 className="text-lg font-semibold text-slate-950">
                Usuarios del estudio
              </h2>
              <p className="text-xs text-slate-500">
                {estudio.data.usuarios} en total
              </p>
            </div>
            {usuarios.isLoading ? (
              <p className="px-5 py-4 text-sm text-slate-500">
                Cargando usuarios…
              </p>
            ) : null}
            {usuarios.isError ? (
              <p className="px-5 py-4 text-sm text-red-700">
                {mensajeErrorPlataforma(usuarios.error)}
              </p>
            ) : null}
            {usuarios.data ? (
              <table className="min-w-full divide-y divide-slate-200 text-sm">
                <thead className="bg-slate-50 text-left text-xs uppercase tracking-wide text-slate-500">
                  <tr>
                    <th className="px-5 py-3">Email</th>
                    <th className="px-5 py-3">Código</th>
                    <th className="px-5 py-3">Nombre</th>
                    <th className="px-5 py-3">Rol</th>
                    <th className="px-5 py-3">Estado</th>
                    <th className="px-5 py-3" />
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {usuarios.data.map((usuario) => (
                    <tr key={usuario.id}>
                      <td className="px-5 py-3 font-medium text-slate-900">
                        {usuario.email}
                      </td>
                      <td className="px-5 py-3">
                        <code
                          data-testid="codigo-usuario"
                          className="select-all font-mono text-xs text-slate-600"
                        >
                          {usuario.codigo ?? "—"}
                        </code>
                      </td>
                      <td className="px-5 py-3 text-slate-700">
                        {usuario.full_name}
                      </td>
                      <td className="px-5 py-3 text-slate-700">
                        {etiquetaRol(usuario.role)}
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
                      <td className="px-5 py-3 text-right">
                        <button
                          type="button"
                          onClick={() => setSeleccionado(usuario)}
                          className="font-medium text-slate-900 underline-offset-2 hover:underline"
                        >
                          Gestionar
                        </button>
                      </td>
                    </tr>
                  ))}
                  {usuarios.data.length === 0 ? (
                    <tr>
                      <td
                        colSpan={6}
                        className="px-5 py-8 text-center text-sm text-slate-500"
                      >
                        Este estudio todavía no tiene usuarios. Crea el primero
                        con «Nuevo usuario».
                      </td>
                    </tr>
                  ) : null}
                </tbody>
              </table>
            ) : null}
          </section>

          {editar ? (
            <Modal
              titulo="Editar estudio"
              descripcion="Cambia el nombre o el estado del estudio. Un estudio inactivo conserva sus datos, pero sus usuarios no pueden operar."
              onClose={() => setEditar(null)}
            >
              <form onSubmit={enviarEstudio} className="space-y-4">
                <label className="block">
                  <span className="mb-1 block text-sm font-medium text-slate-700">
                    Nombre del estudio
                  </span>
                  <input
                    required
                    autoFocus
                    value={editar.nombre}
                    onChange={(event) =>
                      setEditar({ ...editar, nombre: event.target.value })
                    }
                    className="w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
                  />
                </label>
                <label className="flex items-center gap-2 text-sm text-slate-700">
                  <input
                    type="checkbox"
                    checked={editar.activo}
                    onChange={(event) =>
                      setEditar({ ...editar, activo: event.target.checked })
                    }
                  />
                  Estudio activo
                </label>

                {errorEditar ? (
                  <p className="rounded-md bg-red-50 px-3 py-2 text-sm text-red-700">
                    {errorEditar}
                  </p>
                ) : null}

                <div className="flex justify-end gap-2 border-t border-slate-200 pt-4">
                  <button
                    type="button"
                    onClick={() => setEditar(null)}
                    className="rounded-md border border-slate-300 px-3 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50"
                  >
                    Cancelar
                  </button>
                  <button
                    type="submit"
                    disabled={guardarEstudio.isPending}
                    className="rounded-md bg-slate-950 px-3 py-2 text-sm font-medium text-white hover:bg-slate-800 disabled:opacity-60"
                  >
                    {guardarEstudio.isPending
                      ? "Guardando…"
                      : "Guardar estudio"}
                  </button>
                </div>
              </form>
            </Modal>
          ) : null}

          {altaUsuario ? (
            <Modal
              titulo="Nuevo usuario del estudio"
              descripcion={`El usuario se asignará a ${estudio.data.codigo} · ${estudio.data.nombre}.`}
              onClose={() => setAltaUsuario(false)}
              tamano="lg"
            >
              <form
                onSubmit={enviarUsuario}
                className="space-y-4"
                data-testid="form-nuevo-usuario-estudio"
              >
                <div className="grid gap-4 sm:grid-cols-2">
                  <label className="block">
                    <span className="mb-1 block text-sm font-medium text-slate-700">
                      Email
                    </span>
                    <input
                      type="email"
                      required
                      autoFocus
                      value={form.email}
                      onChange={(event) =>
                        setForm({ ...form, email: event.target.value })
                      }
                      className="w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
                    />
                  </label>
                  <label className="block">
                    <span className="mb-1 block text-sm font-medium text-slate-700">
                      Nombre completo
                    </span>
                    <input
                      required
                      value={form.fullName}
                      onChange={(event) =>
                        setForm({ ...form, fullName: event.target.value })
                      }
                      className="w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
                    />
                  </label>
                  <label className="block">
                    <span className="mb-1 block text-sm font-medium text-slate-700">
                      Contraseña inicial
                    </span>
                    <input
                      type="password"
                      required
                      minLength={12}
                      value={form.password}
                      onChange={(event) =>
                        setForm({ ...form, password: event.target.value })
                      }
                      className="w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
                    />
                  </label>
                  <label className="block">
                    <span className="mb-1 block text-sm font-medium text-slate-700">
                      Rol
                    </span>
                    <select
                      value={form.role}
                      onChange={(event) =>
                        setForm({ ...form, role: event.target.value })
                      }
                      className="w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
                    >
                      {ROLES_USUARIO.map((opcion) => (
                        <option key={opcion.valor} value={opcion.valor}>
                          {opcion.etiqueta}
                        </option>
                      ))}
                    </select>
                    <span className="mt-1 block text-xs text-slate-500">
                      {descripcionRol(form.role)}
                    </span>
                  </label>
                  <DiferenciasRoles
                    rolActual={form.role}
                    className="sm:col-span-2"
                  />
                </div>

                {errorUsuario ? (
                  <p className="rounded-md bg-red-50 px-3 py-2 text-sm text-red-700">
                    {errorUsuario}
                  </p>
                ) : null}

                <div className="flex justify-end gap-2 border-t border-slate-200 pt-4">
                  <button
                    type="button"
                    onClick={() => setAltaUsuario(false)}
                    className="rounded-md border border-slate-300 px-3 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50"
                  >
                    Cancelar
                  </button>
                  <button
                    type="submit"
                    disabled={crearUsuario.isPending}
                    className="rounded-md bg-slate-950 px-3 py-2 text-sm font-medium text-white hover:bg-slate-800 disabled:opacity-60"
                  >
                    {crearUsuario.isPending ? "Creando…" : "Crear usuario"}
                  </button>
                </div>
              </form>
            </Modal>
          ) : null}

          {borradoAbierto ? (
            <Modal
              titulo="Borrar estudio"
              descripcion="Esta acción es irreversible: se borrarán el estudio y todos los datos asociados. El historial de auditoría se conserva."
              onClose={() => setBorradoAbierto(false)}
            >
              <div className="space-y-4">
                <div className="rounded-md border border-red-200 bg-red-50 px-3 py-2">
                  <p className="text-sm font-semibold text-red-800">
                    {estudio.data.codigo} · {estudio.data.nombre}
                  </p>
                  <p className="mt-1 text-xs text-red-700">
                    Revisa el desglose antes de confirmar.
                  </p>
                </div>

                {resumenBorrado.isLoading ? (
                  <p className="text-sm text-slate-500">
                    Calculando lo que se borrará…
                  </p>
                ) : null}
                {resumenBorrado.isError ? (
                  <p className="rounded-md bg-red-50 px-3 py-2 text-sm text-red-700">
                    {mensajeErrorPlataforma(resumenBorrado.error)}
                  </p>
                ) : null}

                {resumenBorrado.data ? (
                  <>
                    {resumenBorrado.data.secciones.length === 0 ? (
                      <p className="text-sm text-slate-600">
                        No hay datos asociados: solo se borrará el estudio.
                      </p>
                    ) : (
                      <>
                        <p className="text-sm text-slate-700">
                          Se eliminarán{" "}
                          <strong>{resumenBorrado.data.total_registros}</strong>{" "}
                          registros:
                        </p>
                        <ul
                          className="max-h-64 divide-y divide-slate-100 overflow-y-auto rounded-md border border-slate-200"
                          data-testid="borrado-secciones"
                        >
                          {resumenBorrado.data.secciones.map((seccion) => (
                            <li
                              key={seccion.tabla}
                              data-testid="borrado-seccion"
                              className="flex items-center justify-between gap-3 px-3 py-2 text-sm"
                            >
                              <span className="text-slate-700">
                                {seccion.etiqueta}
                              </span>
                              <span className="font-mono font-medium text-slate-900">
                                {seccion.cantidad}
                              </span>
                            </li>
                          ))}
                        </ul>
                        <p className="text-xs text-slate-500">
                          Las secciones sin registros no se muestran.
                        </p>
                      </>
                    )}
                    {resumenBorrado.data.auditoria_eventos > 0 ? (
                      <p className="text-xs text-slate-500">
                        Se conservarán{" "}
                        {resumenBorrado.data.auditoria_eventos} eventos de
                        auditoría del estudio.
                      </p>
                    ) : null}
                  </>
                ) : null}

                <label className="block">
                  <span className="mb-1 block text-sm font-medium text-slate-700">
                    Escribe el código del estudio para confirmar
                  </span>
                  <input
                    value={confirmacion}
                    onChange={(event) => setConfirmacion(event.target.value)}
                    autoComplete="off"
                    spellCheck={false}
                    className="w-full rounded-md border border-slate-300 px-3 py-2 font-mono text-sm uppercase"
                  />
                </label>

                {errorBorrado ? (
                  <p className="rounded-md bg-red-50 px-3 py-2 text-sm text-red-700">
                    {errorBorrado}
                  </p>
                ) : null}

                <div className="flex justify-end gap-2 border-t border-slate-200 pt-4">
                  <button
                    type="button"
                    onClick={() => setBorradoAbierto(false)}
                    className="rounded-md border border-slate-300 px-3 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50"
                  >
                    Cancelar
                  </button>
                  <button
                    type="button"
                    onClick={() => eliminarEstudio.mutate()}
                    disabled={
                      eliminarEstudio.isPending ||
                      !resumenBorrado.data ||
                      confirmacion.trim().toUpperCase() !==
                        estudio.data.codigo.toUpperCase()
                    }
                    className="rounded-md bg-red-700 px-3 py-2 text-sm font-medium text-white hover:bg-red-800 disabled:opacity-60"
                  >
                    {eliminarEstudio.isPending
                      ? "Borrando…"
                      : "Borrar estudio definitivamente"}
                  </button>
                </div>
              </div>
            </Modal>
          ) : null}

          {seleccionado ? (
            <GestionUsuario
              key={seleccionado.id}
              usuario={seleccionado}
              estudios={estudios.data ?? []}
              onChanged={invalidar}
              onClose={() => setSeleccionado(null)}
            />
          ) : null}
        </>
      ) : null}
    </section>
  );
}
