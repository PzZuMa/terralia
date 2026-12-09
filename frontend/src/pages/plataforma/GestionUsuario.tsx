import { useState, type FormEvent } from "react";

import { mensajeErrorPlataforma } from "@/api/errores";
import {
  actualizarUsuario,
  asignarUsuario,
  borrarUsuarioDefinitivo,
  desactivarUsuario,
  resetearPassword,
} from "@/api/plataforma";
import { Modal } from "@/components/Modal";
import { DiferenciasRoles } from "@/components/DiferenciasRoles";
import type { Estudio, UsuarioPlataforma } from "@/types/plataforma";
import { descripcionRol } from "@/lib/roles";
import { ROLES_USUARIO } from "@/lib/plataforma";

interface Props {
  usuario: UsuarioPlataforma;
  estudios: Estudio[];
  onChanged: () => Promise<void> | void;
  onClose: () => void;
}

export function GestionUsuario({
  usuario,
  estudios,
  onChanged,
  onClose,
}: Props) {
  const [fullName, setFullName] = useState(usuario.full_name);
  const [role, setRole] = useState(usuario.role);
  const [activo, setActivo] = useState(usuario.is_active);
  const [password, setPassword] = useState("");
  const [asientoId, setAsientoId] = useState(usuario.asiento_id);
  const [mensaje, setMensaje] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [ocupado, setOcupado] = useState(false);

  const ejecutar = async (accion: () => Promise<unknown>, exito: string) => {
    setError(null);
    setMensaje(null);
    setOcupado(true);
    try {
      await accion();
      await onChanged();
      setMensaje(exito);
      return true;
    } catch (err) {
      setError(mensajeErrorPlataforma(err));
      return false;
    } finally {
      setOcupado(false);
    }
  };

  const guardar = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    await ejecutar(
      () =>
        actualizarUsuario(usuario.id, {
          full_name: fullName,
          role,
          is_active: activo,
        }),
      "Usuario actualizado.",
    );
  };

  const guardarPassword = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    await ejecutar(async () => {
      await resetearPassword(usuario.id, password);
      setPassword("");
    }, "Contraseña restablecida.");
  };

  const asignar = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    await ejecutar(
      () => asignarUsuario(usuario.id, asientoId),
      "Usuario asignado al estudio.",
    );
  };

  const baja = async () => {
    const confirmado = window.confirm(
      `¿Desactivar a ${usuario.email}? La cuenta dejará de poder iniciar sesión. No se borran sus datos.`,
    );
    if (!confirmado) {
      return;
    }
    const ok = await ejecutar(
      () => desactivarUsuario(usuario.id),
      "Usuario desactivado.",
    );
    if (ok) {
      setActivo(false);
    }
  };

  const borrar = async () => {
    const confirmado = window.confirm(
      `¿Borrar definitivamente a ${usuario.email}? Se elimina la cuenta y no se puede deshacer. Sus datos de negocio se conservan sin usuario asociado.`,
    );
    if (!confirmado) {
      return;
    }
    const borrado = await ejecutar(
      () => borrarUsuarioDefinitivo(usuario.id),
      "Usuario borrado definitivamente.",
    );
    if (borrado) {
      onClose();
    }
  };

  return (
    <Modal
      titulo={`Gestionar ${usuario.email}`}
      descripcion={`Usuario del estudio ${usuario.asiento_codigo}.`}
      onClose={onClose}
      tamano="lg"
    >
      <div data-testid="gestion-usuario">
        {mensaje ? (
          <p className="rounded-md bg-emerald-50 px-3 py-2 text-sm text-emerald-700">
            {mensaje}
          </p>
        ) : null}
        {error ? (
          <p className="mt-3 rounded-md bg-red-50 px-3 py-2 text-sm text-red-700">
            {error}
          </p>
        ) : null}

        <div className="mt-3 rounded-md border border-slate-200 bg-slate-50 px-3 py-2">
          <p className="text-xs font-medium text-slate-500">
            Código de acceso
          </p>
          <code className="mt-0.5 block select-all font-mono text-sm text-slate-900">
            {usuario.codigo ?? "Sin código (usuario heredado)"}
          </code>
          <p className="mt-1 text-xs text-slate-500">
            Es personal y sirve para iniciar sesión en la pestaña «Código de
            acceso».
          </p>
        </div>

        <div className="mt-2 grid gap-5 lg:grid-cols-2">
          <form onSubmit={guardar} className="space-y-3">
            <h3 className="text-sm font-semibold text-slate-800">Datos y rol</h3>
            <label className="block">
              <span className="mb-1 block text-xs font-medium text-slate-600">
                Nombre completo
              </span>
              <input
                value={fullName}
                onChange={(event) => setFullName(event.target.value)}
                required
                className="w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
              />
            </label>
            <label className="block">
              <span className="mb-1 block text-xs font-medium text-slate-600">
                Rol
              </span>
              <select
                value={role}
                onChange={(event) => setRole(event.target.value)}
                className="w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
              >
                {ROLES_USUARIO.map((opcion) => (
                  <option key={opcion.valor} value={opcion.valor}>
                    {opcion.etiqueta}
                  </option>
                ))}
              </select>
              <span className="mt-1 block text-xs text-slate-500">
                {descripcionRol(role)}
              </span>
            </label>
            <label className="flex items-center gap-2 text-sm text-slate-700">
              <input
                type="checkbox"
                checked={activo}
                onChange={(event) => setActivo(event.target.checked)}
              />
              Cuenta activa
            </label>
            <button
              type="submit"
              disabled={ocupado}
              className="rounded-md bg-slate-950 px-3 py-2 text-sm font-medium text-white hover:bg-slate-800 disabled:opacity-60"
            >
              Guardar usuario
            </button>
          </form>

          <div className="space-y-5">
            <form onSubmit={guardarPassword} className="space-y-3">
              <h3 className="text-sm font-semibold text-slate-800">
                Restablecer contraseña
              </h3>
              <label className="block">
                <span className="mb-1 block text-xs font-medium text-slate-600">
                  Nueva contraseña (mínimo 12 caracteres)
                </span>
                <input
                  type="password"
                  minLength={12}
                  required
                  value={password}
                  onChange={(event) => setPassword(event.target.value)}
                  className="w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
                />
              </label>
              <button
                type="submit"
                disabled={ocupado}
                className="rounded-md border border-slate-300 px-3 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-60"
              >
                Restablecer contraseña
              </button>
            </form>

            <form onSubmit={asignar} className="space-y-3">
              <h3 className="text-sm font-semibold text-slate-800">
                Asignar a un estudio
              </h3>
              <select
                value={asientoId}
                onChange={(event) => setAsientoId(event.target.value)}
                required
                className="w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
              >
                <option value="">Selecciona un estudio</option>
                {estudios.map((estudio) => (
                  <option key={estudio.id} value={estudio.id}>
                    {estudio.codigo} · {estudio.nombre}
                  </option>
                ))}
              </select>
              <button
                type="submit"
                disabled={ocupado || !asientoId}
                className="rounded-md border border-slate-300 px-3 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-60"
              >
                Asignar al estudio
              </button>
            </form>

            <div>
              <h3 className="text-sm font-semibold text-slate-800">
                Baja lógica
              </h3>
              <p className="mt-1 text-xs text-slate-500">
                Desactiva la cuenta sin borrar sus datos ni su historial.
              </p>
              <button
                type="button"
                onClick={baja}
                disabled={ocupado || !activo}
                className="mt-2 rounded-md border border-red-200 px-3 py-2 text-sm font-medium text-red-700 hover:bg-red-50 disabled:opacity-60"
              >
                Desactivar usuario
              </button>
            </div>

            <div>
              <h3 className="text-sm font-semibold text-slate-800">
                Borrado definitivo
              </h3>
              <p className="mt-1 text-xs text-slate-500">
                Elimina la cuenta. No se puede deshacer; los datos de negocio se
                conservan sin usuario asociado. Si es el último admin del
                estudio, el estudio quedará sin gestor.
              </p>
              <button
                type="button"
                onClick={borrar}
                disabled={ocupado}
                className="mt-2 rounded-md bg-red-700 px-3 py-2 text-sm font-medium text-white hover:bg-red-800 disabled:opacity-60"
              >
                Borrar usuario definitivamente
              </button>
            </div>
          </div>
        </div>

        <DiferenciasRoles rolActual={role} className="mt-4" />

        <div className="mt-5 flex justify-end border-t border-slate-200 pt-4">
          <button
            type="button"
            onClick={onClose}
            className="rounded-md border border-slate-300 px-3 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50"
          >
            Cerrar
          </button>
        </div>
      </div>
    </Modal>
  );
}
